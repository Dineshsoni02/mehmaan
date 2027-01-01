"""The owner's report, and the view into one chat."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.config import Settings
from app.db import Database
from app.reports import Report, report
from chatting import say
from fake_brain import ScriptedBrain, calls, route
from history import sent
from restaurant import Restaurant, move, order
from test_approvals import accepted

# 00:30 on 10 March in India, which is still 9 March in UTC.
NOW = datetime(2026, 3, 9, 19, 0, tzinfo=UTC)
INDIA = ZoneInfo("Asia/Kolkata")


async def read(rest: Restaurant, settings: Settings, days: int = 3) -> Report:
    db = Database(settings)
    try:
        async with db.tenant_tx(rest.tenant_id) as s:
            return await report(s, rest.tenant_id, "Asia/Kolkata", days, 30, NOW)
    finally:
        await db.close()


def chatted(rest: Restaurant, session: uuid.UUID, at: datetime, last: str = "done") -> None:
    rest.sql(
        """
        WITH c AS (INSERT INTO conversations
            (tenant_id, diner_session_id, table_session_id, created_at)
            SELECT tenant_id, id, table_session_id, :at FROM diner_sessions WHERE id = :s
            RETURNING id)
        INSERT INTO chat_turns (tenant_id, conversation_id, number, message, lang, state,
            created_at) SELECT :t, id, 1, 'Hello', 'en', :last, :at FROM c
        """,
        t=rest.tenant_id,
        s=session,
        at=at,
        last=last,
    )


async def test_orders_count_on_the_restaurants_day_and_hour(
    rest: Restaurant, settings: Settings
) -> None:
    for at in (
        datetime(2026, 3, 7, 23, 59, tzinfo=INDIA),  # the day before the first
        datetime(2026, 3, 8, 0, 0, tzinfo=INDIA),
        datetime(2026, 3, 8, 13, 10, tzinfo=INDIA),
        datetime(2026, 3, 9, 13, 50, tzinfo=INDIA),
        datetime(2026, 3, 10, 0, 20, tzinfo=INDIA),  # 9 March in UTC
    ):
        sent(rest, at)
    found = await read(rest, settings)
    assert [(str(d.day), d.orders) for d in found.days] == [
        ("2026-03-08", 2),
        ("2026-03-09", 1),
        ("2026-03-10", 1),
    ]
    assert found.orders == 4
    assert {h: n for h, n in enumerate(found.hours) if n} == {0: 2, 13: 2}


async def test_outcomes_waiting_time_and_top_dishes(rest: Restaurant, settings: Settings) -> None:
    at = datetime(2026, 3, 9, 13, 0, tzinfo=INDIA)
    for waited in (10, 20, 60):
        sent(rest, at, waited_s=waited, quantity=2)
    sent(rest, at, "cancelled", "item_unavailable", waited_s=30, dish="Dal makhani", quantity=9)
    sent(rest, at, "cancelled", "diner_cancelled")
    sent(rest, at, "rejected", "kitchen_busy", dish="Dal makhani", quantity=9)
    sent(rest, at, "rejected", "timed_out")
    sent(rest, at, "awaiting_staff", dish="Masala chai")
    r = await read(rest, settings)
    assert (r.orders, r.accepted, r.rejected, r.timed_out, r.cancelled_by_staff) == (8, 3, 1, 1, 1)
    assert (r.accept_median_s, r.accept_p90_s) == (25, 51)
    assert [(i.name_en, i.quantity) for i in r.top] == [("Kulfi", 6), ("Masala chai", 1)]


async def test_what_the_assistant_did(rest: Restaurant, settings: Settings) -> None:
    at = datetime(2026, 3, 9, 13, 0, tzinfo=INDIA)
    before, after = at - timedelta(minutes=5), at + timedelta(minutes=5)
    sent(rest, at)  # never wrote
    chatted(rest, sent(rest, at), before)  # asked, then ordered
    chatted(rest, sent(rest, at), after)  # ordered, then asked
    chatted(rest, sent(rest, at), after, last="failed")  # no answer and no order after it
    chatted(rest, sent(rest, at), before, last="failed")  # no answer, but ordered anyway
    handed = sent(rest, at)
    chatted(rest, handed, before)
    rest.sql(
        "INSERT INTO tickets (tenant_id, table_session_id, diner_session_id, kind, created_at)"
        " SELECT tenant_id, table_session_id, id, 'complaint', :at FROM diner_sessions"
        " WHERE id = :s",
        s=handed,
        at=at,
    )
    rest.sql(
        "INSERT INTO ai_spend (tenant_id, day, spent_nano_usd) VALUES (:t, '2026-03-09', 1500),"
        " (:t, '2026-03-01', 9999)",
        t=rest.tenant_id,
    )
    r = await read(rest, settings)
    assert (r.orders, r.orders_with_assistant) == (6, 3)
    assert (r.chats, r.chats_completed) == (5, 3)
    assert r.handoffs == {"person": 0, "complaint": 1, "refund": 0}
    assert (r.ai_cost_nano_usd, r.chat_days) == (1500, 30)


async def test_a_new_restaurant_has_an_empty_report(rest: Restaurant) -> None:
    owner = await rest.staff("owner")
    r = (await owner.get("/api/staff/reports?days=30")).json()
    assert (len(r["days"]), sum(r["hours"]), r["top"], r["accept_median_s"]) == (30, 0, [], None)
    for days in (0, 93):
        assert (await owner.get(f"/api/staff/reports?days={days}")).status_code == 422


async def test_the_owner_follows_a_chat_step_by_step(
    rest: Restaurant, brain: ScriptedBrain
) -> None:
    diner, staff, owner = await rest.diner("7"), await rest.staff(), await rest.staff("owner")
    search: tuple[str, dict[str, Any]] = ("search_menu", {"query": "paneer"})
    brain.will(route("menu"), calls(search), "We have paneer tikka.")
    await say(diner, "Something with paneer?")
    brain.will(route("menu"), RuntimeError("broken"))
    await say(diner, "And now?")
    await diner.post("/api/diner/chat/person")
    o = await accepted(rest, diner, staff)
    assert (await diner.post(f"/api/diner/orders/{o['id']}/cancel")).status_code == 202

    [chat] = (await owner.get("/api/staff/chats")).json()["chats"]
    assert (chat["table"], chat["turns"], chat["failed"]) == ("7", 2, 1)
    assert (chat["handed_over"], chat["first_message"]) == (True, "Something with paneer?")
    assert chat["cost_nano_usd"] > 0
    detail = (await owner.get(f"/api/staff/chats/{chat['id']}")).json()
    first, second = detail["turns"]
    assert (first["state"], first["skill"], first["message"]) == (
        "done",
        "menu",
        "Something with paneer?",
    )
    assert [s["tool"] for s in first["steps"] if "tool" in s] == ["search_menu"]
    assert any(e["kind"] == "text" and "paneer tikka" in e["text"] for e in first["shown"])
    assert first["input_tokens"] > 0
    assert (second["state"], second["error"]) == ("failed", "RuntimeError")
    assert detail["tickets"][0]["kind"] == "person"
    assert detail["approvals"][0]["action"] == "cancel_accepted_order"
    assert rest.sql("SELECT count(*) FROM audit_log WHERE action = 'chat.viewed'") == [(1,)]
    older = (await owner.get("/api/staff/chats", params={"before": chat["started_at"]})).json()
    assert older["chats"] == []


@pytest.mark.parametrize("state", ["accepted", "ready"])
async def test_an_order_that_is_still_open_counts(rest: Restaurant, state: str) -> None:
    diner, staff, owner = await rest.diner(), await rest.staff(), await rest.staff("owner")
    o = await order(diner, rest, {"Kulfi": 1})
    for step in ("accepted", "preparing", "ready")[: 1 if state == "accepted" else 3]:
        await move(staff, o["id"], step)
    r = (await owner.get("/api/staff/reports?days=1")).json()
    assert (r["orders"], r["accepted"]) == (1, 1)
    assert 0 <= r["accept_median_s"] < 60
