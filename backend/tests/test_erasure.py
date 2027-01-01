"""X-PRV-01: what "delete my data" really removes. Looked at as the database's superuser,
because row-level security would hide a leftover from everybody else."""

from __future__ import annotations

import asyncio
import io
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from cryptography.fernet import Fernet

from app import restore
from app.config import Settings
from app.customers import phone_hash
from app.db import Database
from app.logs import JsonFormatter
from app.private import Vault
from app.worker import tidy
from chatting import post, say
from databases import with_db
from fake_brain import ScriptedBrain, route
from restaurant import Browser, Restaurant, move, order
from test_approvals import accepted, ask_to_cancel, waiting
from test_bookings import book, local
from test_customers import ME, NUMBERS, say_yes


def open_for_bookings(rest: Restaurant) -> None:
    rest.sql("UPDATE tenants SET bookings_enabled = true")


MARK = "zanzibar-marker"  # in everything the guest writes


def everywhere(db_env: dict[str, str], *needles: bytes) -> dict[str, int]:
    """In how many rows of which tables one of `needles` is found, in any column."""
    found = {}
    name = db_env["DATABASE_URL"].rsplit("/", 1)[1]
    admin = with_db(db_env["ADMIN_DATABASE_URL"], name)
    with psycopg.connect(admin, autocommit=True) as conn:
        tables = conn.execute(
            "SELECT schemaname, tablename FROM pg_tables"
            " WHERE schemaname IN ('public', 'assistant_memory')"
        ).fetchall()
        assert len(tables) > 30
        for schema, table in tables:
            rows = conn.execute(f'SELECT t::text FROM "{schema}"."{table}" t').fetchall()
            hits = sum(
                any(n.decode("latin-1") in row[0] or n.hex() in row[0] for n in needles)
                for row in rows
            )
            if hits:
                found[table] = hits
    return found


async def a_full_visit(
    rest: Restaurant, brain: ScriptedBrain, diner: Browser, staff: Browser
) -> None:
    """Leaves a trace in every place that can hold one."""
    brain.will(route("menu"), f"You said {MARK}. We have paneer.")
    await say(diner, f"Hello, {MARK}")
    o = await accepted(rest, diner, staff)
    await ask_to_cancel(diner, o)
    await waiting(staff)
    await rest.change("UPDATE approvals SET reason = :m", m=MARK)
    await diner.post("/api/diner/chat/person")
    await rest.change("UPDATE tickets SET message = :m", m=MARK)


async def test_X_PRV_01_a_guest_deletes_everything_from_their_phone(
    rest: Restaurant, brain: ScriptedBrain, db_env: dict[str, str], settings: Settings
) -> None:
    diner, staff, neighbour = await rest.diner(), await rest.staff(), await rest.diner()
    await say_yes(diner, name=MARK, diet="veg", messages=True, phone=NUMBERS[0])
    await say_yes(neighbour, name="Somebody else")
    await a_full_visit(rest, brain, diner, staff)
    vault = Vault(settings.data_key.get_secret_value())
    [(guest_id, thread)] = rest.sql(
        "SELECT d.customer_id, c.thread_id::text FROM conversations c"
        " JOIN diner_sessions d ON d.id = c.diner_session_id"
    )
    [(approval_thread,)] = rest.sql("SELECT thread_id::text FROM approvals")
    traces = [
        MARK.encode(),
        phone_hash(vault, rest.tenant_id, NUMBERS[0]),
        thread.encode(),
        approval_thread.encode(),
    ]
    before = everywhere(db_env, *traces)
    assert set(before) >= {
        "conversations",
        "chat_turns",
        "chat_events",
        "checkpoints",
        "checkpoint_blobs",
        "checkpoint_writes",
        "approvals",
        "tickets",
        "customers",
    }, before
    orders = rest.sql("SELECT id, state, total_paise FROM orders")
    [(me_id,)] = rest.sql("SELECT id FROM diner_sessions WHERE customer_id = :c", c=guest_id)
    answers = "SELECT count(*) FROM idempotency_keys WHERE actor = :a"
    assert rest.sql(answers, a=f"diner:{me_id}")[0][0] > 1

    assert (await diner.delete(ME)).status_code == 200

    assert everywhere(db_env, *traces) == {}
    # Of the stored answers only the one to this request is left, which says "erased".
    assert rest.sql(answers, a=f"diner:{me_id}") == [(1,)]
    # The guest's random ID is left in the audit log, and leads nowhere.
    assert set(everywhere(db_env, str(guest_id).encode())) == {"audit_log"}
    assert rest.sql("SELECT count(*) FROM customers") == [(1,)], "the neighbour stays"
    assert rest.sql("SELECT count(*) FROM consents") == [(1,)]
    assert rest.sql("SELECT id, state, total_paise FROM orders") == orders, "the bill stays"
    assert not [c for c in diner.cookies if c.startswith("mh_guest")]
    me = (await diner.get(ME)).json()
    assert (me["remembered"], me["name"], me["usual"]) == (False, None, [])
    # The visit goes on, and the guest starts from nothing.
    brain.will(route("menu"), "Hello.")
    assert (await say(diner, "Are you there?")).text == "Hello."
    again = await diner.post("/api/diner/session", json={"token": rest.token("9")})
    assert again.status_code == 200
    assert (await diner.get(ME)).json()["remembered"] is False


async def test_X_PRV_01_works_for_a_guest_who_was_never_remembered(
    rest: Restaurant, brain: ScriptedBrain, db_env: dict[str, str]
) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    await a_full_visit(rest, brain, diner, staff)
    assert everywhere(db_env, MARK.encode())
    assert (await diner.delete(ME)).json() == {"erased": True}
    assert everywhere(db_env, MARK.encode()) == {}


async def test_X_PRV_01_a_chat_that_is_running_cannot_write_itself_back(
    rest: Restaurant, brain: ScriptedBrain, db_env: dict[str, str]
) -> None:
    diner = await rest.diner()
    go = asyncio.Event()

    async def slow(_: Any) -> str:
        await go.wait()
        return f"An answer with {MARK}."

    brain.will(route("menu"), slow)
    await post(diner, f"Hello, {MARK}")
    async with asyncio.timeout(10):
        while len(brain.asked) < 2:
            await asyncio.sleep(0.02)
    assert (await diner.delete(ME)).status_code == 200
    go.set()
    await asyncio.sleep(1)
    assert everywhere(db_env, MARK.encode()) == {}
    brain.reset()
    brain.will(route("menu"), "Hello.")
    assert (await say(diner, "Again")).text == "Hello."


async def test_X_PRV_01_the_owner_deletes_a_number_with_its_bookings(
    rest: Restaurant, db_env: dict[str, str], settings: Settings
) -> None:
    open_for_bookings(rest)
    first, second = await rest.diner("1"), await rest.diner("2")
    await say_yes(first, messages=True, phone=NUMBERS[0])
    await say_yes(second, messages=True, phone=NUMBERS[0])
    await say_yes(second)  # said no later: only the fingerprint is left
    await book(rest, local(2, 20), phone=NUMBERS[0])
    await book(rest, local(2, 21), phone=NUMBERS[1])
    vault = Vault(settings.data_key.get_secret_value())
    mark = phone_hash(vault, rest.tenant_id, NUMBERS[0])
    assert everywhere(db_env, mark) == {"customers": 2, "bookings": 1}
    owner = await rest.staff("owner")
    done = await owner.post("/api/staff/erase-number", json={"phone": "99999-00001"})
    assert done.json() == {"guests": 2, "bookings": 1}
    assert everywhere(db_env, mark) == {}
    assert rest.sql("SELECT count(*) FROM bookings") == [(1,)], "the other number stays"
    nobody = await owner.post("/api/staff/erase-number", json={"phone": NUMBERS[2]})
    assert nobody.json() == {"guests": 0, "bookings": 0}


async def test_X_PRV_01_the_owner_deletes_one_guest_and_the_same_number(rest: Restaurant) -> None:
    open_for_bookings(rest)
    diner = await rest.diner()
    await say_yes(diner, messages=True, phone=NUMBERS[0])
    await book(rest, local(2, 20), phone=NUMBERS[0])
    owner = await rest.staff("owner")
    [guest] = (await owner.get("/api/staff/customers")).json()["customers"]
    done = await owner.delete(f"/api/staff/customers/{guest['id']}")
    assert done.json() == {"guests": 1, "bookings": 1}
    assert (await diner.get(ME)).json()["remembered"] is False


async def test_X_PRV_01_a_guest_deletes_a_booking_with_its_link(
    rest: Restaurant, db_env: dict[str, str], settings: Settings
) -> None:
    open_for_bookings(rest)
    link = (await book(rest, local(2, 20), phone=NUMBERS[0])).json()["token"]
    guest = rest.browser()
    assert (await guest.delete(f"/api/bookings/{link}")).json() == {"erased": True}
    assert rest.sql("SELECT * FROM bookings") == []
    assert (await guest.get(f"/api/bookings/{link}")).status_code == 404
    vault = Vault(settings.data_key.get_secret_value())
    assert everywhere(db_env, phone_hash(vault, rest.tenant_id, NUMBERS[0])) == {}


async def test_X_PRV_01_old_guests_are_forgotten_without_asking(
    rest: Restaurant, brain: ScriptedBrain, db_env: dict[str, str], settings: Settings
) -> None:
    old, recent = await rest.diner("1"), await rest.diner("2")
    await say_yes(old, name="Old")
    await say_yes(recent, name="Recent")
    brain.will(route("menu"), "Hello.")
    await say(old, MARK)
    rest.sql(
        "UPDATE customers SET last_seen_at = :at WHERE id ="
        " (SELECT customer_id FROM diner_sessions d JOIN conversations c"
        " ON c.diner_session_id = d.id)",
        at=datetime.now(UTC) - timedelta(days=settings.retain_customers_days, minutes=1),
    )
    db = Database(settings)
    try:
        await tidy(db, rest.tenant_id, settings)
    finally:
        await db.close()
    assert rest.sql("SELECT count(*) FROM customers") == [(1,)]
    assert (await recent.get(ME)).json()["name"] == "Recent"
    assert everywhere(db_env, MARK.encode()) == {}


async def test_X_PRV_01_after_a_restore_the_logs_say_whom_to_delete_again(
    rest: Restaurant,
    brain: ScriptedBrain,
    db_env: dict[str, str],
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same rows come back, as they do with a backup, and go again."""
    caplog.set_level(logging.INFO)
    diner, staff = await rest.diner(), await rest.staff()
    await say_yes(diner, name="Asha")
    await move(staff, (await order(diner, rest, {"Kulfi": 1}))["id"], "accepted")
    [(guest_id, session_id)] = rest.sql(
        "SELECT customer_id, id FROM diner_sessions WHERE customer_id IS NOT NULL"
    )
    await diner.delete(ME)
    logs = "\n".join(JsonFormatter().format(r) for r in caplog.records)
    assert "Asha" not in logs
    rest.sql(
        "INSERT INTO customers (id, tenant_id, token_hash) VALUES (:id, :t, :h)",
        id=guest_id,
        t=rest.tenant_id,
        h=uuid.uuid4().bytes,
    )
    rest.sql("UPDATE diner_sessions SET customer_id = :c WHERE id = :s", c=guest_id, s=session_id)
    monkeypatch.setattr(restore, "get_settings", lambda: settings)
    noise = 'not json\n{"msg": "other"}\n[1]\n2027-01-02T00:00:00Z '
    assert await restore.erase_again(io.StringIO(noise + logs)) >= 1
    assert rest.sql("SELECT * FROM customers") == []


async def test_X_OPS_03_the_wrong_data_key_is_noticed(
    rest: Restaurant, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    await say_yes(await rest.diner(), name="Asha", messages=True, phone=NUMBERS[0])
    monkeypatch.setattr(restore, "get_settings", lambda: settings)
    good, bad = await restore.check_key()
    assert (good >= 2, bad) == (True, 0)
    other = type(settings.data_key)(Fernet.generate_key().decode())
    monkeypatch.setattr(
        restore, "get_settings", lambda: settings.model_copy(update={"data_key": other})
    )
    assert await restore.check_key() == (0, good)
