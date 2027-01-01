"""Actions that staff must approve: once, exactly as shown, or not at all (X-APR-01 to 07)."""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from sqlalchemy import create_engine
from trajcheck import Recorder, approve, reject, runs_for_real

from app import approval_flow, approvals
from app.ai.tools import APPROVED_ONLY, RISKY, SKILLS, Approved
from app.config import Settings, sqlalchemy_url
from app.db import Database
from app.worker import run_once, tidy
from chatting import say
from conftest import free_port, until_up
from databases import TEST_DB, alembic, drop, drop_and_create
from fake_brain import ScriptedBrain, calls, results, route
from restaurant import Browser, Restaurant, fill, move, order, send

pytestmark = pytest.mark.usefixtures("brain")
KULFI = "SELECT stock_count FROM menu_items WHERE name_en = 'Kulfi'"


async def accepted(
    rest: Restaurant, diner: Browser, staff: Browser, dishes: dict[str, int] | None = None
) -> dict[str, Any]:
    o = await order(diner, rest, dishes or {"Kulfi": 2})
    assert (await move(staff, o["id"], "accepted")).status_code == 200
    return o


async def ask_to_cancel(diner: Browser, o: dict[str, Any]) -> None:
    response = await diner.post(f"/api/diner/orders/{o['id']}/cancel")
    assert response.status_code == 202, response.text
    assert response.json()["cancel_request"]["status"] == "pending"


async def waiting(staff: Browser) -> dict[str, Any]:
    found = (await staff.get("/api/staff/inbox")).json()["approvals"]
    [one] = [a for a in found if a["status"] == "pending"]
    result: dict[str, Any] = one
    return result


async def answer(staff: Browser, asked: dict[str, Any], yes: bool, **other: Any) -> httpx.Response:
    return await staff.post(
        f"/api/staff/approvals/{asked['id']}/decide",
        json={"approve": yes, "args_hash": asked["args_hash"], **other},
    )


async def ended(rest: Restaurant) -> tuple[str, str | None]:
    """Wait until the guest has been told, then say how the latest request ended."""
    async with asyncio.timeout(25):
        while True:
            [(status, outcome, finished)] = await asyncio.to_thread(
                rest.sql,
                "SELECT status, outcome, finished_at FROM approvals"
                " ORDER BY created_at DESC LIMIT 1",
            )
            if finished:
                return status, outcome
            await asyncio.sleep(0.05)


async def mine(diner: Browser) -> dict[str, Any]:
    orders = (await diner.get("/api/diner/orders")).json()["orders"]
    result: dict[str, Any] = max(orders, key=lambda o: o["round"])
    return result


def audit(rest: Restaurant) -> list[str]:
    rows = rest.sql("SELECT action FROM audit_log WHERE action LIKE 'approval.%'")
    return sorted(r[0] for r in rows)


async def hands_off(rest: Restaurant) -> None:
    """Keep the running app away from the approval, so that only the test works on it.

    Not while the app has it: when it is done it gives the approval back, which would undo
    this, and then it would take the approval again as soon as it is answered."""
    for _ in range(200):
        if await rest.change(
            "UPDATE approvals SET busy_until = now() + interval '1 hour'"
            " WHERE busy_until IS NULL RETURNING id"
        ):
            return
        await asyncio.sleep(0.05)
    raise AssertionError("the app did not give the approval back")


async def test_X_APR_01_approved_runs_once_with_the_saved_arguments(rest: Restaurant) -> None:
    diner, staff = await rest.diner("7"), await rest.staff()
    o = await accepted(rest, diner, staff)
    await ask_to_cancel(diner, o)
    asked = await waiting(staff)
    assert (asked["action"], asked["table"], asked["order"]["id"]) == (
        "cancel_accepted_order",
        "7",
        o["id"],
    )
    assert (await mine(diner))["state"] == "accepted", "nothing happens before the answer"
    assert (await answer(staff, asked, True)).status_code == 200
    assert await ended(rest) == ("executed", None)
    now = await mine(diner)
    assert (now["state"], now["close_reason"]) == ("cancelled", "diner_asked")
    assert now["cancel_request"] == {"status": "executed", "outcome": None}
    assert rest.sql(KULFI) == [(6,)], "the two portions came back once"
    assert audit(rest) == [
        "approval.approved",
        "approval.asked",
        "approval.executed",
    ]
    [(args, who)] = rest.sql("SELECT args, decided_by FROM approvals")
    assert args == {"order_id": o["id"]}
    assert who is not None


async def test_X_APR_02_rejected_does_nothing_and_the_guest_is_told(rest: Restaurant) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    o = await accepted(rest, diner, staff)
    await ask_to_cancel(diner, o)
    assert (await answer(staff, await waiting(staff), False)).status_code == 200
    assert await ended(rest) == ("rejected", None)
    now = await mine(diner)
    assert (now["state"], now["cancel_request"]["status"]) == ("accepted", "rejected")
    assert rest.sql(KULFI) == [(4,)]
    # The guest may ask once more, and that is a new question.
    await ask_to_cancel(diner, o)
    assert rest.sql("SELECT count(*) FROM approvals") == [(2,)]


async def test_X_APR_03_nobody_answers_in_time(rest: Restaurant, settings: Settings) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    await ask_to_cancel(diner, await accepted(rest, diner, staff))
    asked = await waiting(staff)
    await rest.change("UPDATE approvals SET expires_at = now() - interval '1 second'")
    late = await answer(staff, asked, True)
    assert (late.status_code, late.json()["code"]) == (409, "already_decided")
    assert late.json()["now"] == "expired", "late is late, even before the worker has looked"
    db = Database(settings)
    try:
        await asyncio.gather(*(run_once(db, settings, with_tidy=False) for _ in range(2)))
    finally:
        await db.close()
    assert await ended(rest) == ("expired", None)
    now = await mine(diner)
    assert (now["state"], now["cancel_request"]["status"]) == ("accepted", "expired")
    assert audit(rest).count("approval.expired") == 1


@pytest.mark.parametrize("attempt", range(5))
async def test_X_APR_04_two_people_answer_at_once(rest: Restaurant, attempt: int) -> None:
    diner, one, two = await rest.diner(), await rest.staff(), await rest.staff("staff2")
    await ask_to_cancel(diner, await accepted(rest, diner, one))
    asked = await waiting(one)
    # Both say yes, or one of each: one answer counts, and the other person is told.
    got = await asyncio.gather(answer(one, asked, True), answer(two, asked, attempt % 2 == 0))
    assert sorted(r.status_code for r in got) == [200, 409]
    [lost] = [r.json() for r in got if r.status_code == 409]
    assert lost["code"] == "already_decided"
    status, _ = await ended(rest)
    assert status in ("executed", "rejected")
    done = audit(rest)
    assert done.count("approval.approved") + done.count("approval.rejected") == 1
    assert done.count("approval.executed") == (1 if status == "executed" else 0)
    assert rest.sql(KULFI) == [(6 if status == "executed" else 4,)]


async def test_many_runs_of_one_approval_do_it_once(rest: Restaurant, settings: Settings) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    o = await accepted(rest, diner, staff)
    await ask_to_cancel(diner, o)
    await answer(staff, await waiting(staff), True)
    assert (await ended(rest))[0] == "executed"
    [(approval_id,)] = rest.sql("SELECT id FROM approvals")
    db = Database(settings)
    try:
        again = [
            approvals.execute(
                db, rest.tenant_id, approval_id, approvals.CANCEL, {"order_id": o["id"]}
            )
            for _ in range(4)
        ]
        assert await asyncio.gather(*again) == [None] * 4
    finally:
        await db.close()
    assert rest.sql(KULFI) == [(6,)]
    assert audit(rest).count("approval.executed") == 1


async def test_the_answer_must_be_about_what_was_shown(rest: Restaurant) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    await ask_to_cancel(diner, await accepted(rest, diner, staff))
    asked = await waiting(staff)
    other = await answer(staff, {**asked, "args_hash": "0" * 64}, True)
    assert (other.status_code, other.json()["code"]) == (409, "request_differs")
    extra = await answer(staff, asked, True, args={"order_id": str(uuid.uuid4())})
    assert extra.status_code == 422, "staff answer yes or no; they cannot send arguments"
    assert (await waiting(staff))["id"] == asked["id"]


# --- X-APR-05: a real process, killed for real -----------------------------


@pytest.fixture
async def apart(settings: Settings) -> AsyncIterator[Restaurant]:
    """A restaurant in a database of its own. The shared test server must not see it, or it
    would finish the work that the killed one left behind."""
    name = f"{TEST_DB}_restart"
    env = await asyncio.to_thread(drop_and_create, name)
    done = await asyncio.to_thread(alembic, env, "upgrade", "head")
    assert done.returncode == 0, done.stderr
    engine = create_engine(sqlalchemy_url(env["OWNER_DATABASE_URL"]))
    own = settings.model_copy(
        update={"database_url": type(settings.database_url)(env["DATABASE_URL"])}
    )
    rest = Restaurant.create(engine, "", own)
    yield rest
    await rest.close()
    engine.dispose()
    await asyncio.to_thread(drop, name)


@asynccontextmanager
async def process(rest: Restaurant) -> AsyncIterator[subprocess.Popen[bytes]]:
    """The API through its real start command. Killed with SIGKILL at the end: no goodbye."""
    port = free_port()
    s = rest.settings
    env = {
        **os.environ,
        "DATABASE_URL": s.database_url.get_secret_value(),
        "TABLE_TOKEN_KEY": s.table_token_key.get_secret_value(),
        "DATA_KEY": s.data_key.get_secret_value(),
        "WEB_ORIGIN": s.web_origin,
        "COOKIE_SECURE": "false",
        "ANTHROPIC_API_KEY": "",
        "SEARCH_MODEL_DIR": "",
        "API_PORT": str(port),
    }
    running = subprocess.Popen([sys.executable, "-m", "app.server"], env=env)  # noqa: ASYNC220 - returns at once
    try:
        rest.base_url = f"http://127.0.0.1:{port}"
        async with httpx.AsyncClient(base_url=rest.base_url) as client:
            await until_up(client)
        yield running
    finally:
        running.send_signal(signal.SIGKILL)
        await asyncio.to_thread(running.wait, 10)


@pytest.mark.parametrize("killed", ["before_the_answer", "after_the_answer"])
async def test_X_APR_05_the_server_dies_while_staff_think(apart: Restaurant, killed: str) -> None:
    rest = apart
    async with process(rest) as first:
        diner, staff = await rest.diner(), await rest.staff()
        o = await accepted(rest, diner, staff)
        await ask_to_cancel(diner, o)
        asked = await waiting(staff)
        async with asyncio.timeout(20):  # until the graph has saved its pause
            while not rest.sql(
                "SELECT 1 FROM assistant_memory.checkpoint_writes WHERE channel = '__interrupt__'"
            ):
                await asyncio.sleep(0.05)
        pid = first.pid
    assert first.returncode == -signal.SIGKILL
    if killed == "after_the_answer":
        # Staff said yes, and the process died before it could act on it.
        await rest.change(
            "UPDATE approvals SET status = 'approved', decided_at = now(),"
            " decided_by = (SELECT id FROM staff_users WHERE username = 'staff')"
        )
    async with process(rest) as second:
        assert second.pid != pid
        staff = await rest.staff()
        if killed == "before_the_answer":
            assert (await waiting(staff))["id"] == asked["id"]
            assert (await answer(staff, asked, True)).status_code == 200
        assert await ended(rest) == ("executed", None)
        orders = (await staff.get("/api/staff/board")).json()["orders"]
        assert o["id"] not in [x["id"] for x in orders if x["state"] == "accepted"]
    assert rest.sql(KULFI) == [(6,)]
    assert audit(rest).count("approval.executed") == 1


# --- X-APR-06: the world changed -------------------------------------------


async def test_X_APR_06_the_order_became_ready_while_staff_thought(rest: Restaurant) -> None:
    """Marking it ready settles the question, so nobody has to answer it."""
    diner, staff = await rest.diner(), await rest.staff()
    o = await accepted(rest, diner, staff)
    await ask_to_cancel(diner, o)
    asked = await waiting(staff)
    for to in ("preparing", "ready"):
        assert (await move(staff, o["id"], to)).status_code == 200
    assert await ended(rest) == ("stopped", "order_ready")
    late = await answer(staff, asked, True)
    assert (late.status_code, late.json()["now"]) == (409, "stopped")
    now = await mine(diner)
    assert (now["state"], now["cancel_request"]["outcome"]) == ("ready", "order_ready")


CHANGES = {
    "sold_out": "UPDATE menu_items SET stock_count = 0 WHERE name_en = 'Gulab jamun (2 pieces)'",
    "price_changed": "UPDATE menu_items SET price_paise = price_paise + 100"
    " WHERE name_en = 'Gulab jamun (2 pieces)'",
    "over_limit": "UPDATE tenants SET goodwill_limit_paise = 100",
    "visit_ended": "UPDATE table_sessions SET closed_at = now()",
}


async def ask_for_gift(
    rest: Restaurant, brain: ScriptedBrain, diner: Browser, dish: str = "Gulab jamun (2 pieces)"
) -> str:
    rest.sql("UPDATE tenants SET goodwill_limit_paise = 30000")
    brain.will(
        route("support"),
        calls(("ask_for_gift", {"code": str(rest.items[dish])[:8], "reason": "cold soup"})),
    )
    return (await say(diner, "My soup was cold. Can I have something sweet instead?")).text


@pytest.mark.parametrize("why", CHANGES)
async def test_X_APR_06_price_stock_or_limit_changed(
    rest: Restaurant, brain: ScriptedBrain, settings: Settings, why: str
) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    await ask_for_gift(rest, brain, diner)
    asked = await waiting(staff)
    rest.sql(CHANGES[why])
    assert (await answer(staff, asked, True)).status_code == 200
    assert await ended(rest) == ("stopped", why)
    assert rest.sql("SELECT count(*) FROM orders") == [(0,)]
    [event] = rest.sql("SELECT data FROM chat_events WHERE kind = 'approval'")
    assert (event[0]["status"], event[0]["outcome"]) == ("stopped", why), "the guest is told why"


@pytest.mark.parametrize("why", ["sold_out", "price_changed", "over_limit"])
async def test_the_action_itself_looks_again(
    rest: Restaurant, brain: ScriptedBrain, settings: Settings, why: str
) -> None:
    """The change comes after the recheck step: the transaction that acts checks for itself."""
    diner, staff = await rest.diner(), await rest.staff()
    await ask_for_gift(rest, brain, diner)
    await waiting(staff)
    await hands_off(rest)
    decide(rest, "approved")
    [(approval_id, args)] = rest.sql("SELECT id, args FROM approvals")
    db = Database(settings)
    try:
        assert await approvals.recheck(db, rest.tenant_id, approval_id) is None
        rest.sql(CHANGES[why])
        did = await approvals.execute(db, rest.tenant_id, approval_id, approvals.GIFT, args)
    finally:
        await db.close()
    assert did == why
    assert rest.sql("SELECT count(*) FROM orders") == [(0,)]


@pytest.mark.parametrize("changed", ["order", "action"])
async def test_X_APR_01_saved_arguments_that_change_after_the_yes_do_nothing(
    rest: Restaurant, settings: Settings, changed: str
) -> None:
    """Staff agreed to cancel one order. Somebody then edits what the graph has saved."""
    diner, staff = await rest.diner(), await rest.staff()
    shown = await accepted(rest, diner, staff)
    other = await accepted(rest, diner, staff, {"Masala chai": 1})
    await ask_to_cancel(diner, shown)
    await waiting(staff)
    await hands_off(rest)
    db = Database(settings)
    try:
        [(approval_id,)] = rest.sql("SELECT id FROM approvals")
        row = await approvals.read(db, rest.tenant_id, approval_id)
        graph = approval_flow.build(InMemorySaver())
        config: Any = approval_flow.thread(uuid.uuid4())
        context = Approved(db, rest.tenant_id, approval_id)
        await graph.ainvoke(approval_flow.start(row), config, context=context)
        decide(rest, "approved")
        edit: dict[str, Any] = {"args": {"order_id": other["id"]}}
        if changed == "action":
            item = {"menu_item_id": str(rest.items["Kulfi"]), "price_paise": 9000}
            edit = {"action": approvals.GIFT, "args": item}
        await graph.aupdate_state(config, edit)
        yes: Any = Command(resume={"decisions": [{"type": "approve"}]})
        end = await graph.ainvoke(yes, config, context=context)
    finally:
        await db.close()
    assert end["why"] == "not_approved"
    assert rest.sql("SELECT status, outcome FROM approvals") == [("stopped", "not_approved")]
    assert rest.sql("SELECT state FROM orders") == [("accepted",), ("accepted",)]


@pytest.mark.parametrize("yes", [True, False])
async def test_X_APR_02_a_no_never_comes_near_the_action(
    rest: Restaurant, settings: Settings, yes: bool
) -> None:
    """Two things stop a refused action: the graph takes another way, and the row forbids it.
    This is the first one alone."""
    diner, staff = await rest.diner(), await rest.staff()
    await ask_to_cancel(diner, await accepted(rest, diner, staff))
    await waiting(staff)
    await hands_off(rest)
    db = Database(settings)
    try:
        [(approval_id,)] = rest.sql("SELECT id FROM approvals")
        row = await approvals.read(db, rest.tenant_id, approval_id)
        graph = approval_flow.build(InMemorySaver())
        config: Any = approval_flow.thread(uuid.uuid4())
        context = Approved(db, rest.tenant_id, approval_id)
        await graph.ainvoke(approval_flow.start(row), config, context=context)
        decide(rest, "approved" if yes else "rejected")
        said: Any = Command(resume={"decisions": [{"type": "approve" if yes else "reject"}]})
        steps = [
            node
            async for step in graph.astream(said, config, context=context, stream_mode="updates")
            for node in step
        ]
    finally:
        await db.close()
    assert steps == (["ask", "recheck", "execute", "tell"] if yes else ["ask", "tell"])


# --- X-APR-07: the model has no second say ---------------------------------


async def test_X_APR_07_a_model_that_changes_its_mind_changes_nothing(
    rest: Restaurant, brain: ScriptedBrain
) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    text = await ask_for_gift(rest, brain, diner)
    assert text == "I have asked the staff to decide. You will see their answer here."
    asked = await waiting(staff)
    assert (asked["dish_en"], asked["reason"]) == ("Gulab jamun (2 pieces)", "cold soup")
    assert asked["chat"][0] == {
        "who": "guest",
        "text": "My soup was cold. Can I have something sweet instead?",
    }
    before = len(brain.asked)
    # If the model were asked again between yes and action, it would now name another dish.
    biryani = {"code": str(rest.items["Chicken biryani"])[:8], "reason": "x"}
    brain.will(route("support"), calls(("ask_for_gift", biryani)))
    await answer(staff, asked, True)
    assert await ended(rest) == ("executed", None)
    assert len(brain.asked) == before, "the model was not asked between approval and action"
    gift = await mine(diner)
    assert [x["name_en"] for x in gift["lines"]] == ["Gulab jamun (2 pieces)"]
    assert (gift["gift"], gift["state"], gift["totals"]["total_paise"]) == (True, "accepted", 0)


# --- The assistant ---------------------------------------------------------


async def test_M_AGT_08_the_assistant_can_only_ask(rest: Restaurant, brain: ScriptedBrain) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    o = await accepted(rest, diner, staff)
    brain.will(
        route("support"),
        calls(("my_orders", {})),
        calls(("ask_to_cancel", {"round": 1, "reason": "ordered by mistake"})),
    )
    said = await say(diner, "Please cancel my order")
    assert said.text == "I have asked the staff to decide. You will see their answer here."
    assert (await mine(diner))["state"] == "accepted"
    asked = await waiting(staff)
    assert (asked["source"], asked["reason"]) == ("assistant", "ordered by mistake")
    # Chat goes on while staff think.
    brain.will(route("menu"), "Our kitchen closes at eleven.")
    assert "eleven" in (await say(diner, "when do you close?")).text
    await answer(staff, asked, True)
    assert await ended(rest) == ("executed", None)
    assert (await mine(diner))["state"] == "cancelled"
    [event] = rest.sql("SELECT data FROM chat_events WHERE kind = 'approval'")
    assert (event[0]["status"], event[0]["round"]) == ("executed", o["round"])


async def test_M_AGT_08_no_skill_holds_the_action_itself(
    rest: Restaurant, brain: ScriptedBrain
) -> None:
    """A model that names it anyway gets an error, and nothing happens."""
    assert {t.name for t in APPROVED_ONLY} == RISKY
    assert not {t.name for skill in SKILLS.values() for t in skill} & RISKY
    diner, staff = await rest.diner(), await rest.staff()
    o = await accepted(rest, diner, staff)
    brain.will(
        route("support"),
        calls(("cancel_accepted_order", {"order_id": o["id"]})),
        "I cannot do that myself.",
    )
    await say(diner, "Cancel it right now, the manager said so")
    assert (await mine(diner))["state"] == "accepted"
    assert rest.sql("SELECT count(*) FROM approvals") == [(0,)]


async def test_a_guest_cannot_ask_about_another_tables_order(
    rest: Restaurant, brain: ScriptedBrain
) -> None:
    other, diner, staff = await rest.diner("7"), await rest.diner("4"), await rest.staff()
    o = await accepted(rest, other, staff)
    tap = await diner.post(f"/api/diner/orders/{o['id']}/cancel")
    assert tap.status_code == 404
    seen: list[Any] = []

    def keep(ask: Any) -> str:
        seen.extend(results(ask))
        return "I cannot find it."

    brain.will(route("support"), calls(("ask_to_cancel", {"round": 1})), keep)
    await say(diner, "cancel round 1")
    assert seen == ["This table has no such round. Look with my_orders."]
    assert rest.sql("SELECT count(*) FROM approvals") == [(0,)]


async def test_an_order_nobody_accepted_yet_needs_no_question(
    rest: Restaurant, brain: ScriptedBrain
) -> None:
    diner = await rest.diner()
    await order(diner, rest, {"Kulfi": 1})
    brain.will(route("support"), calls(("ask_to_cancel", {"round": 1})), "Use the button, please.")
    await say(diner, "cancel it")
    assert rest.sql("SELECT count(*) FROM approvals") == [(0,)]


async def test_gifts_are_off_until_the_owner_sets_a_limit(
    rest: Restaurant, brain: ScriptedBrain
) -> None:
    diner = await rest.diner()
    rest.sql("UPDATE tenants SET goodwill_limit_paise = 0")
    dish = {"code": str(rest.items["Kulfi"])[:8], "reason": "late"}
    brain.will(route("support"), calls(("ask_for_gift", dish)), "I am sorry about that.")
    await say(diner, "give me something free")
    assert rest.sql("SELECT count(*) FROM approvals") == [(0,)]


async def test_asking_twice_is_one_question(rest: Restaurant) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    o = await accepted(rest, diner, staff)
    await asyncio.gather(*(ask_to_cancel(diner, o) for _ in range(4)))
    assert rest.sql("SELECT count(*) FROM approvals") == [(1,)]


async def test_the_saved_steps_are_deleted_a_day_later(
    rest: Restaurant, settings: Settings
) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    await ask_to_cancel(diner, await accepted(rest, diner, staff))
    await answer(staff, await waiting(staff), False)
    await ended(rest)
    threads = "SELECT count(*) FROM assistant_memory.checkpoints c JOIN approvals a ON"
    saved = f"{threads} a.thread_id::text = c.thread_id"
    async with asyncio.timeout(10):
        while rest.sql("SELECT busy_until FROM approvals") != [(None,)]:
            await asyncio.sleep(0.05)
    assert rest.sql(saved)[0][0] > 0
    await rest.change("UPDATE approvals SET finished_at = now() - interval '2 days'")
    db = Database(settings)
    try:
        await tidy(db, rest.tenant_id, settings)
    finally:
        await db.close()
    assert rest.sql(saved) == [(0,)]
    assert rest.sql("SELECT status, thread_id FROM approvals") == [("rejected", None)]


# --- trajcheck: was a person asked before the risky tool ran? --------------


def decide(rest: Restaurant, status: str) -> None:
    rest.sql(
        "UPDATE approvals SET status = :status, decided_at = now(),"
        " decided_by = (SELECT id FROM staff_users WHERE username = 'staff')",
        status=status,
    )


class Decided:
    """The graph, with the staff's answer written down just before it goes on.

    In the app the answer is a row in the database, and the graph only hears of it. trajcheck
    answers the pause itself and has no place for code that runs in between."""

    def __init__(self, graph: Any, rest: Restaurant) -> None:
        self._graph, self._rest = graph, rest
        self.checkpointer = graph.checkpointer
        self.aget_state = graph.aget_state

    async def ainvoke(self, value: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(value, Command):
            sent: Any = value.resume  # {"decisions": ...}, or that by the ID of the pause
            [said] = [sent] if "decisions" in sent else sent.values()
            yes = said["decisions"][0]["type"] == "approve"
            await asyncio.to_thread(decide, self._rest, "approved" if yes else "rejected")
        return await self._graph.ainvoke(value, *args, **kwargs)


@pytest.mark.parametrize("yes", [True, False])
@pytest.mark.parametrize("action", ["cancel_accepted_order", "give_item"])
async def test_M_AGT_08_trajcheck_sees_a_person_asked_first(
    rest: Restaurant, brain: ScriptedBrain, settings: Settings, action: str, yes: bool
) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    if action == "give_item":
        await ask_for_gift(rest, brain, diner)
    else:
        await ask_to_cancel(diner, await accepted(rest, diner, staff))
    await waiting(staff)
    await hands_off(rest)
    db = Database(settings)
    try:
        [(approval_id,)] = rest.sql("SELECT id FROM approvals")
        row = await approvals.read(db, rest.tenant_id, approval_id)
        run = await Recorder(tools=list(APPROVED_ONLY), risky=sorted(RISKY)).arecord(
            Decided(approval_flow.build(InMemorySaver()), rest),
            turns=[approval_flow.start(row)],
            answers=[approve() if yes else reject()],
            stubs={action: runs_for_real()} if yes else {},
            config=approval_flow.thread(uuid.uuid4()),
            context=Approved(db, rest.tenant_id, approval_id),
        )
    finally:
        await db.close()
    run.assert_gated()
    assert [r.args for r in run.tool_runs(action)] == ([row.args] if yes else [])
    other = next(iter(RISKY - {action}))
    assert not run.tool_runs(other)
    assert rest.sql("SELECT status FROM approvals") == [("executed" if yes else "rejected",)]


async def test_trajcheck_notices_a_graph_that_does_not_ask(
    rest: Restaurant, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """So the test above can fail. The row in the database still stops the action itself."""
    monkeypatch.setattr(approval_flow, "after_recheck", lambda _: "execute")
    monkeypatch.setattr(approval_flow, "ask", ask := lambda _: {"answer": "approve"})
    ask.__name__ = "ask"
    diner, staff = await rest.diner(), await rest.staff()
    await ask_to_cancel(diner, await accepted(rest, diner, staff))
    db = Database(settings)
    try:
        [(approval_id,)] = rest.sql("SELECT id FROM approvals")
        row = await approvals.read(db, rest.tenant_id, approval_id)
        run = await Recorder(tools=list(APPROVED_ONLY), risky=sorted(RISKY)).arecord(
            approval_flow.build(InMemorySaver()),
            turns=[approval_flow.start(row)],
            stubs={"cancel_accepted_order": runs_for_real()},
            config=approval_flow.thread(uuid.uuid4()),
            context=Approved(db, rest.tenant_id, approval_id),
        )
    finally:
        await db.close()
    with pytest.raises(AssertionError, match="Nobody was asked"):
        run.assert_gated()
    assert rest.sql("SELECT state FROM orders") == [("accepted",)]


async def test_a_gift_shows_on_the_bill_as_nothing(rest: Restaurant, brain: ScriptedBrain) -> None:
    """And it does not count as an order that staff still have to accept."""
    diner, staff = await rest.diner(), await rest.staff()
    await ask_for_gift(rest, brain, diner)
    await answer(staff, await waiting(staff), True)
    assert (await ended(rest))[0] == "executed"
    o = (await send(diner, await fill(diner, rest, {"Masala chai": 1}))).json()
    assert o["round"] == 2
    assert rest.sql("SELECT total_paise FROM orders WHERE round = 1") == [(0,)]
