"""Guests who asked to be remembered: consent, groups, drafts, recipients."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.config import Settings
from app.db import Database
from app.drafts import STOP
from app.logs import JsonFormatter
from app.models import Tenant
from app.segments import sort_guests
from app.worker import tidy
from fake_brain import ScriptedBrain
from restaurant import Browser, Restaurant, make_offer, move, order

ME = "/api/diner/me"
NUMBERS = ("+919999900001", "+919999900002", "+919999900003")  # made up


async def say_yes(diner: Browser, **changes: Any) -> dict[str, Any]:
    body = {"remember": True, "messages": False, **changes}
    response = await diner.put(ME, json=body)
    assert response.status_code == 200, response.text
    return dict((await diner.get(ME)).json())


async def recount(rest: Restaurant, settings: Settings) -> None:
    db = Database(settings)
    try:
        async with db.tenant_tx(rest.tenant_id) as s:
            tenant = await s.get_one(Tenant, rest.tenant_id)
            await sort_guests(s, rest.tenant_id, tenant.high_value_paise, datetime.now(UTC))
    finally:
        await db.close()


async def exported(owner: Browser, segment: str) -> list[dict[str, str]]:
    draft = (await owner.post("/api/staff/drafts", json={"segment": segment})).json()
    response = await owner.get(f"/api/staff/drafts/{draft['id']}/recipients.csv")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return list(csv.DictReader(io.StringIO(response.text.removeprefix("\ufeff"))))


# --- M-CRM-01 --------------------------------------------------------------


async def test_M_CRM_01_without_consent_nothing_is_stored(rest: Restaurant) -> None:
    diner = await rest.diner()
    await order(diner, rest, {"Kulfi": 1})
    me = (await diner.get(ME)).json()
    assert (me["remembered"], me["usual"]) == (False, [])
    for body in (
        {"diet": "veg", "messages": False},
        {"name": "Asha", "messages": False},
        {"remember": False, "messages": False, "diet": "veg"},
        {"remember": "yes", "messages": False, "diet": "veg"},
        {"remember": True, "messages": False, "phone": NUMBERS[0]},  # no yes to messages
        {"remember": True, "messages": True, "phone": "12345"},
    ):
        assert (await diner.put(ME, json=body)).status_code == 422, body
    assert rest.sql("SELECT * FROM customers") == []
    assert rest.sql("SELECT * FROM consents") == []
    assert rest.sql("SELECT DISTINCT customer_id FROM diner_sessions") == [(None,)]
    assert not [c for c in diner.cookies if c.startswith("mh_guest")]


async def test_M_CRM_01_only_a_yes_to_messages_makes_a_recipient(
    rest: Restaurant, settings: Settings
) -> None:
    staff, owner = await rest.staff(), await rest.staff("owner")
    wishes: list[dict[str, Any] | None] = [
        None,
        {"name": "Only remembered"},
        {"name": "Ticked, no number", "messages": True},
        {"name": "Asha", "messages": True, "phone": "99999 00001", "lang": "hi"},
    ]
    for table, wish in zip("1234", wishes, strict=True):
        diner = await rest.diner(table)
        await move(staff, (await order(diner, rest, {"Kulfi": 1}))["id"], "accepted")
        if wish:
            await say_yes(diner, **wish)
    await recount(rest, settings)
    found = (await owner.get("/api/staff/customers")).json()
    assert found["total"] == 3
    assert found["segments"][0] == {"segment": "new", "guests": 3, "recipients": 1}
    assert await exported(owner, "new") == [{"phone": NUMBERS[0], "name": "Asha", "language": "hi"}]
    assert await exported(owner, "lapsed") == []


async def test_M_CRM_01_a_no_counts_at_once_and_takes_the_number_away(
    rest: Restaurant, settings: Settings
) -> None:
    staff, owner = await rest.staff(), await rest.staff("owner")
    diner = await rest.diner()
    await move(staff, (await order(diner, rest, {"Kulfi": 1}))["id"], "accepted")
    me = await say_yes(diner, messages=True, phone=NUMBERS[0])
    assert (me["messages"], me["phone_masked"]) == (True, "•••• 0001")
    await recount(rest, settings)
    draft = (await owner.post("/api/staff/drafts", json={"segment": "new"})).json()
    me = await say_yes(diner)  # the draft is older than this no
    assert (me["remembered"], me["messages"], me["phone_masked"]) == (True, False, None)
    sent = await owner.get(f"/api/staff/drafts/{draft['id']}/recipients.csv")
    assert sent.text.splitlines()[1:] == []
    assert rest.sql("SELECT phone_sealed FROM customers") == [(None,)]
    assert rest.sql("SELECT purpose, granted FROM consents ORDER BY at, purpose DESC") == [
        ("remember", True),
        ("messages", True),
        ("messages", False),
    ]


async def test_M_CRM_01_a_no_on_one_phone_counts_for_the_number(
    rest: Restaurant, settings: Settings
) -> None:
    """Anyone can type any number. The careful answer wins."""
    staff, owner = await rest.staff(), await rest.staff("owner")
    first, second = await rest.diner("1"), await rest.diner("2")
    for diner in (first, second):
        await move(staff, (await order(diner, rest, {"Kulfi": 1}))["id"], "accepted")
        await say_yes(diner, messages=True, phone=NUMBERS[0])
    await recount(rest, settings)
    assert len(await exported(owner, "new")) == 1, "one number, one message"
    await say_yes(second)
    assert await exported(owner, "new") == []


async def test_the_database_holds_no_number_without_a_yes(rest: Restaurant) -> None:
    await say_yes(await rest.diner(), messages=True, phone=NUMBERS[0])
    with pytest.raises(Exception, match="number_needs_consent"):
        rest.sql("UPDATE customers SET messages = false")


# --- Being recognised ------------------------------------------------------


async def test_a_remembered_phone_is_known_at_the_next_visit(rest: Restaurant) -> None:
    diner, staff = await rest.diner("4"), await rest.staff()
    await move(staff, (await order(diner, rest, {"Kulfi": 3, "Dal makhani": 1}))["id"], "accepted")
    await say_yes(diner, name="Asha", diet="veg")
    again = await diner.post("/api/diner/session", json={"token": rest.token("9")})
    assert again.status_code == 200
    me = (await diner.get(ME)).json()
    assert (me["remembered"], me["name"], me["diet"]) == (True, "Asha", "veg")
    assert me["usual"] == [str(rest.items["Kulfi"]), str(rest.items["Dal makhani"])]
    assert rest.sql("SELECT count(*) FROM customers") == [(1,)]
    # Another phone at the same table is somebody else.
    assert (await (await rest.diner("9")).get(ME)).json()["remembered"] is False


async def test_the_guest_cookie_opens_nothing_when_it_is_changed_or_foreign(
    make_restaurant: Any,
) -> None:
    a, b = await make_restaurant(), await make_restaurant()
    diner = await a.diner()
    await say_yes(diner, name="Asha")
    [(name, value)] = [(k, v) for k, v in diner.cookies.items() if k.startswith("mh_guest")]
    secret = value.split(".", 1)[1]
    for restaurant, cookie in (
        (a, f"{value[:-1]}{'0' if value[-1] != '0' else '1'}"),
        (a, f"{a.tenant_id.hex}."),
        (b, value),
        (b, f"{b.tenant_id.hex}.{secret}"),
    ):
        thief = restaurant.browser()
        for key in (name, f"mh_guest_{b.tenant_id.hex[:12]}"):
            thief.cookies.set(key, cookie)
        token = restaurant.token("7")
        assert (await thief.post("/api/diner/session", json={"token": token})).status_code == 200
        assert (await thief.get(ME)).json()["remembered"] is False


async def test_the_same_yes_sent_twice_makes_one_guest(rest: Restaurant) -> None:
    diner = await rest.diner()
    body = {"remember": True, "messages": False, "name": "Asha"}
    first, second = await asyncio.gather(
        *(diner.put(ME, json=body, key="same-yes-1") for _ in range(2))
    )
    assert (first.status_code, second.status_code) == (200, 200)
    assert rest.sql("SELECT count(*) FROM customers") == [(1,)]


# --- M-CRM-02 --------------------------------------------------------------

# Days ago of each visit, rupees of each, and the groups that follow from it.
HISTORIES: list[tuple[list[float], int, set[str]]] = [
    ([], 0, set()),
    ([0.1], 300, {"new"}),
    ([29.9], 300, {"new"}),
    ([30.1], 300, set()),  # one visit, no longer new, not yet lapsed
    ([59.9], 300, set()),
    ([60.1], 300, {"lapsed"}),
    ([5, 20], 300, set()),  # two visits: neither new nor regular
    ([1, 45, 89.9], 300, {"regular"}),
    ([1, 45, 90.1], 300, set()),
    ([61, 70, 80], 300, {"lapsed"}),  # came often, but not any more
    ([1, 2, 3, 4, 5], 1000, {"regular", "high_value"}),  # exactly the limit
    ([1], 5000, {"new", "high_value"}),
    ([1], 4999, {"new"}),
    ([179.9], 5000, {"lapsed", "high_value"}),
    ([180.1], 5000, {"lapsed"}),
]


async def test_M_CRM_02_segments_follow_the_definitions(
    rest: Restaurant, settings: Settings
) -> None:
    """A history written straight into the database, one guest for each row above."""
    owner = await rest.staff("owner")
    guests = {}
    for days, rupees, expected in HISTORIES:
        guest = uuid.uuid4()
        guests[str(guest)] = (len(days), expected)
        rest.sql(
            "INSERT INTO customers (id, tenant_id, token_hash) VALUES (:id, :t, :h)",
            id=guest,
            t=rest.tenant_id,
            h=guest.bytes,
        )
        for ago in days:
            visit(rest, guest, ago, rupees * 100)
    refused = uuid.uuid4()
    guests[str(refused)] = (0, set())
    rest.sql(
        "INSERT INTO customers (id, tenant_id, token_hash) VALUES (:id, :t, :h)",
        id=refused,
        t=rest.tenant_id,
        h=refused.bytes,
    )
    for state, reason in (("rejected", "timed_out"), ("cancelled", "diner_cancelled")):
        visit(rest, refused, 1, 900_000, state, reason)
    await recount(rest, settings)
    found = (await owner.get("/api/staff/customers")).json()["customers"]
    got = {c["id"]: (c["visits"], set(c["segments"])) for c in found}
    assert got == guests
    lapsed = (await owner.get("/api/staff/customers?segment=lapsed")).json()["customers"]
    assert {c["id"] for c in lapsed} == {k for k, v in guests.items() if "lapsed" in v[1]}


async def test_M_CRM_02_two_orders_at_one_table_are_one_visit(
    rest: Restaurant, settings: Settings
) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    await say_yes(diner)
    for _ in range(2):
        await move(staff, (await order(diner, rest, {"Kulfi": 1}))["id"], "accepted")
    db = Database(settings)
    try:
        await tidy(db, rest.tenant_id, settings)  # the worker does it
    finally:
        await db.close()
    assert rest.sql("SELECT visits, segments FROM customers") == [(1, ["new"])]


async def test_the_owner_sets_what_high_value_means(rest: Restaurant, settings: Settings) -> None:
    guest = uuid.uuid4()
    rest.sql(
        "INSERT INTO customers (id, tenant_id, token_hash) VALUES (:id, :t, :h)",
        id=guest,
        t=rest.tenant_id,
        h=guest.bytes,
    )
    visit(rest, guest, 1, 100_000)
    owner = await rest.staff("owner")
    now = (await owner.get("/api/staff/settings")).json()
    saved = await owner.put("/api/staff/settings", json={**now, "high_value_paise": 100_000})
    assert saved.status_code == 200
    await recount(rest, settings)
    assert rest.sql("SELECT segments FROM customers") == [(["new", "high_value"],)]


def visit(
    rest: Restaurant,
    guest: uuid.UUID,
    days_ago: float,
    paise: int,
    state: str = "served",
    reason: str | None = None,
) -> None:
    at = datetime.now(UTC) - timedelta(days=days_ago)
    rest.sql(
        """
        WITH v AS (INSERT INTO table_sessions (tenant_id, table_id, opened_at, closed_at)
                VALUES (:t, :table, :at, :at) RETURNING id),
            d AS (INSERT INTO diner_sessions
                (tenant_id, table_session_id, token_hash, code_version, expires_at, customer_id)
                SELECT :t, id, :hash, 1, :at, :guest FROM v RETURNING id, table_session_id),
            c AS (INSERT INTO carts (tenant_id, diner_session_id, submitted_at)
                SELECT :t, id, :at FROM d RETURNING id, diner_session_id)
        INSERT INTO orders (tenant_id, table_session_id, diner_session_id, cart_id, cart_version,
            number, round, state, close_reason, item_count, subtotal_paise, cgst_paise,
            sgst_paise, round_off_paise, total_paise, submitted_at, expires_at)
        SELECT :t, d.table_session_id, d.id, c.id, 1, :number, 1, :state, :reason, 1, :paise,
            0, 0, 0, :paise, :at, :at FROM d, c
        """,
        t=rest.tenant_id,
        table=rest.tables["4"],
        at=at,
        hash=uuid.uuid4().bytes,
        guest=guest,
        number=uuid.uuid4().int % 1_000_000_000,
        state=state,
        reason=reason,
        paise=paise,
    )


# --- M-CRM-03 --------------------------------------------------------------


async def test_M_CRM_03_numbers_are_masked_everywhere_but_in_the_export(
    rest: Restaurant, settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    staff, owner = await rest.staff(), await rest.staff("owner")
    diner = await rest.diner()
    await move(staff, (await order(diner, rest, {"Kulfi": 1}))["id"], "accepted")
    await say_yes(diner, name="Asha Example", messages=True, phone=NUMBERS[0])
    await recount(rest, settings)
    listed = await owner.get("/api/staff/customers")
    [guest] = listed.json()["customers"]
    assert (guest["name"], guest["phone_masked"]) == ("Asha Example", "•••• 0001")
    detail = await owner.get(f"/api/staff/customers/{guest['id']}")
    notes = {"notes": "Likes the corner table"}
    path = f"/api/staff/customers/{guest['id']}/notes"
    assert (await owner.put(path, json=notes)).status_code == 200
    me = await diner.get(ME)
    for response in (listed, detail, me):
        assert NUMBERS[0][3:] not in response.text
    [row] = await exported(owner, "new")
    assert row["phone"] == NUMBERS[0]
    # Stored answers, audit, events, and the columns themselves.
    everything = "".join(
        str(rest.sql(f"SELECT t::text FROM {table} t"))
        for table in ("idempotency_keys", "audit_log", "stream_events", "customers", "consents")
    )
    logs = "\n".join(JsonFormatter().format(r) for r in caplog.records)
    for secret in (NUMBERS[0][3:], "Asha Example", "corner table"):
        assert secret not in logs
        assert secret not in everything
        assert secret.encode().hex() not in everything
    audit = rest.sql("SELECT detail FROM audit_log WHERE action = 'recipients.exported'")
    assert audit == [({"count": 1},)]


async def test_M_CRM_03_a_name_cannot_become_a_formula(
    rest: Restaurant, settings: Settings
) -> None:
    diner, staff = await rest.diner(), await rest.staff()
    await move(staff, (await order(diner, rest, {"Kulfi": 1}))["id"], "accepted")
    await say_yes(diner, name='=HYPERLINK("x")', messages=True, phone=NUMBERS[0])
    await recount(rest, settings)
    [row] = await exported(await rest.staff("owner"), "new")
    assert row["name"] == '\'=HYPERLINK("x")'


async def test_only_the_owner_sees_guests_drafts_reports_and_chats(rest: Restaurant) -> None:
    staff = await rest.staff()
    some = uuid.uuid4()
    for method, path, body in (
        ("GET", "/api/staff/customers", None),
        ("GET", f"/api/staff/customers/{some}", None),
        ("PUT", f"/api/staff/customers/{some}/notes", {"notes": "x"}),
        ("DELETE", f"/api/staff/customers/{some}", None),
        ("POST", "/api/staff/erase-number", {"phone": NUMBERS[0]}),
        ("GET", "/api/staff/drafts", None),
        ("POST", "/api/staff/drafts", {"segment": "new"}),
        ("PUT", f"/api/staff/drafts/{some}", {"body_en": "x", "body_hi": "x"}),
        ("DELETE", f"/api/staff/drafts/{some}", None),
        ("GET", f"/api/staff/drafts/{some}/recipients.csv", None),
        ("GET", "/api/staff/reports", None),
        ("GET", "/api/staff/chats", None),
        ("GET", f"/api/staff/chats/{some}", None),
    ):
        assert (await staff.request(method, path, json=body)).status_code == 403, path


# --- Drafts ----------------------------------------------------------------


@pytest.mark.parametrize("segment", ["new", "regular", "lapsed", "high_value"])
async def test_a_template_draft_names_the_offer_as_code_knows_it(
    rest: Restaurant, segment: str
) -> None:
    owner = await rest.staff("owner")
    offer = make_offer(
        rest, percent_bp=1000, name_en="10% off", ends_at=datetime(2040, 3, 5, 12, tzinfo=UTC)
    )
    draft = await owner.post("/api/staff/drafts", json={"segment": segment, "offer_id": offer})
    assert draft.status_code == 201, draft.text
    body = draft.json()
    assert "For you: 10% off, until 5 March 2040." in body["body_en"]
    assert "हमारा ऑफ़र, 5 मार्च 2040 तक" in body["body_hi"]
    assert body["body_en"].endswith(STOP[0])
    assert body["body_hi"].endswith(STOP[1])
    plain = (await owner.post("/api/staff/drafts", json={"segment": segment})).json()
    assert "For you" not in plain["body_en"]
    edit = {"body_en": "Hello", "body_hi": "नमस्ते"}
    path = f"/api/staff/drafts/{body['id']}"
    assert (await owner.put(path, json=edit)).json()["body_en"] == "Hello"
    assert (await owner.delete(path)).status_code == 200
    assert [d["id"] for d in (await owner.get("/api/staff/drafts")).json()] == [plain["id"]]


async def test_an_offer_that_is_over_cannot_be_promised(rest: Restaurant) -> None:
    owner = await rest.staff("owner")
    over = make_offer(rest, percent_bp=1000, ends_at=datetime.now(UTC) - timedelta(minutes=1))
    off = make_offer(rest, percent_bp=1000, active=False)
    for offer in (over, off):
        body = {"segment": "new", "offer_id": offer}
        assert (await owner.post("/api/staff/drafts", json=body)).status_code == 409


async def test_the_assistant_writes_a_draft_without_seeing_a_guest(
    rest: Restaurant, brain: ScriptedBrain, settings: Settings
) -> None:
    diner, owner = await rest.diner(), await rest.staff("owner")
    await say_yes(diner, name="Asha Example", messages=True, phone=NUMBERS[0])
    offer = make_offer(rest, percent_bp=1000, name_en="Ten percent off")
    brain.will([], json.dumps({"en": "Come and see us. [[offer]]", "hi": "फिर आइए। [[offer]]"}))
    body = {"segment": "lapsed", "offer_id": offer, "source": "assistant"}
    draft = (await owner.post("/api/staff/drafts", json=body)).json()
    assert draft["body_en"].startswith("Come and see us. Ten percent off, until ")
    assert draft["source"] == "assistant"
    [ask] = brain.asked
    seen = ask.system + str(ask.messages)
    for secret in ("Asha", NUMBERS[0][3:], "0001", "Ten percent"):
        assert secret not in seen
    assert rest.sql("SELECT calls, spent_nano_usd > 0 FROM ai_spend") == [(1, True)]


@pytest.mark.parametrize(
    "words",
    [
        {"en": "Come again, 50% off! [[offer]]", "hi": "आइए [[offer]]"},
        {"en": "A free dessert waits. It is free. [[offer]]", "hi": "आइए [[offer]]"},
        {"en": "Only until the 5th. [[offer]]", "hi": "आइए [[offer]]"},
        {"en": "Come again.", "hi": "आइए [[offer]]"},  # left the offer out
        {"en": "[[offer]] and [[offer]]", "hi": "आइए [[offer]]"},
        {"en": "[[offer]] for [[name]]", "hi": "आइए [[offer]]"},
        {"en": "", "hi": ""},
        {"text": "wrong shape"},
    ],
)
async def test_a_draft_with_a_promise_of_its_own_is_refused(
    rest: Restaurant, brain: ScriptedBrain, words: dict[str, str]
) -> None:
    owner = await rest.staff("owner")
    brain.will([], json.dumps(words))
    body = {"segment": "new", "offer_id": make_offer(rest, percent_bp=1000), "source": "assistant"}
    response = await owner.post("/api/staff/drafts", json=body)
    assert (response.status_code, response.json()["code"]) == (502, "draft_failed")
    assert rest.sql("SELECT * FROM message_drafts") == []


async def test_without_the_assistant_the_template_still_works(rest: Restaurant) -> None:
    owner = await rest.staff("owner")
    rest.sql("UPDATE tenants SET ai_enabled = false")
    asked = await owner.post("/api/staff/drafts", json={"segment": "new", "source": "assistant"})
    assert asked.status_code == 503
    assert (await owner.post("/api/staff/drafts", json={"segment": "new"})).status_code == 201
