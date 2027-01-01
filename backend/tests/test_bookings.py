"""Booking a table from the public link."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.bookings import Rules, at, check_time
from app.config import Settings
from app.db import Database
from app.private import Vault
from app.security import CookieToken
from app.worker import tidy
from chatting import say
from conftest import serve
from fake_brain import ScriptedBrain, calls, results, route
from restaurant import Browser, Restaurant

INDIA = ZoneInfo("Asia/Kolkata")
PHONE = "+919999900001"  # made up


@pytest.fixture
async def open_house(rest: Restaurant) -> Restaurant:
    """Takes bookings every day from 12:00 to 01:00, for 90 minutes, at most 8 people."""
    rest.sql(
        "UPDATE tenants SET bookings_enabled = true, booking_opens_min = 720,"
        " booking_closes_min = 1500, booking_closed_weekdays = '{}', booking_max_party = 8,"
        " booking_stay_min = 90"
    )
    return rest


def local(days: int, hour: int, minute: int = 0) -> datetime:
    day = datetime.now(INDIA).date() + timedelta(days=days)
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=INDIA)


async def book(rest: Restaurant, when: datetime, party: int = 2, **other: Any) -> httpx.Response:
    key = other.pop("key", None)
    body = {
        "starts_at": when.isoformat(),
        "party_size": party,
        "name": "Asha Test",
        "phone": f"99999{uuid.uuid4().int % 100000:05d}",
        **other,
    }
    return await rest.browser().post(f"/api/public/{rest.slug}/bookings", json=body, key=key)


async def listed(staff: Browser) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = (await staff.get("/api/staff/bookings")).json()["bookings"]
    return found


async def test_M_BKG_01_two_bookings_for_the_last_table(open_house: Restaurant) -> None:
    rest = open_house
    rest.sql("UPDATE dining_tables SET active = (label = '4')")
    got = await asyncio.gather(*(book(rest, local(2, 20)) for _ in range(6)))
    assert sorted(r.status_code for r in got) == [201] + [409] * 5
    assert {r.json()["code"] for r in got if r.status_code == 409} == {"booking_full"}
    # Half an hour later still overlaps. Right after it does not.
    assert (await book(rest, local(2, 20, 30))).status_code == 409
    assert (await book(rest, local(2, 21, 30))).status_code == 201


async def test_M_BKG_01_the_database_itself_refuses(open_house: Restaurant) -> None:
    rest = open_house
    assert (await book(rest, local(2, 20))).status_code == 201
    copy = (
        "INSERT INTO bookings (tenant_id, dining_table_id, party_size, starts_at, ends_at, status,"
        " name_sealed, phone_sealed, phone_hash, token_hash) SELECT tenant_id, dining_table_id,"
        " party_size, starts_at + interval '1 hour', ends_at + interval '1 hour', 'confirmed',"
        " name_sealed, phone_sealed, phone_hash, 'another' FROM bookings"
    )
    with pytest.raises(Exception, match="no_double_booking"):
        rest.sql(copy)


async def test_bookings_at_once_take_different_tables(open_house: Restaurant) -> None:
    rest = open_house
    rest.sql("UPDATE dining_tables SET active = (label IN ('4', '5', '6'))")
    got = await asyncio.gather(*(book(rest, local(2, 20)) for _ in range(5)))
    assert sorted(r.status_code for r in got) == [201, 201, 201, 409, 409]
    assert rest.sql("SELECT count(DISTINCT dining_table_id) FROM bookings") == [(3,)]


async def test_M_BKG_02_times_and_sizes(open_house: Restaurant) -> None:
    rest = open_house
    day = local(3, 0).date()
    rest.sql("UPDATE tenants SET booking_closed_weekdays = ARRAY[:d]", d=day.isoweekday())
    for when, code in (
        (datetime.now(UTC) - timedelta(hours=1), "booking_past"),
        (datetime.now(UTC) + timedelta(minutes=5), "booking_past"),
        (local(40, 20), "booking_too_far"),
        (local(2, 9), "booking_closed"),
        (local(3, 20), "booking_closed"),
    ):
        got = await book(rest, when)
        assert (got.status_code, got.json()["code"]) == (422, code), when
    # More people than one table takes: staff get it, and no table is held.
    big = await book(rest, local(2, 20), 14)
    assert big.status_code == 201
    [b] = await listed(await rest.staff())
    assert (b["party_size"], b["table"], b["status"]) == (14, None, "requested")
    for party in (0, 51, -1):
        assert (await book(rest, local(2, 20), party)).status_code == 422
    rest.sql("UPDATE tenants SET bookings_enabled = false")
    assert (await book(rest, local(2, 20))).json()["code"] == "bookings_off"


async def test_a_party_never_gets_a_table_that_is_too_small(open_house: Restaurant) -> None:
    rest = open_house
    rest.sql("UPDATE dining_tables SET seats = CASE label WHEN '4' THEN 2 ELSE 4 END")
    rest.sql("UPDATE dining_tables SET active = (label IN ('4', '5'))")
    assert (await book(rest, local(2, 20), 4)).status_code == 201
    full = await book(rest, local(2, 20), 3)
    assert (full.status_code, full.json()["code"]) == (409, "booking_full"), "4 only seats 2"
    assert (await book(rest, local(2, 20), 2)).status_code == 201


async def test_a_booking_that_has_begun_cannot_be_cancelled(open_house: Restaurant) -> None:
    rest = open_house
    token = (await book(rest, local(2, 20))).json()["token"]
    rest.sql("UPDATE bookings SET starts_at = now() - interval '1 minute'")
    gone = await rest.browser().post(f"/api/bookings/{token}/cancel")
    assert (gone.status_code, gone.json()["code"]) == (409, "booking_moved_on")
    assert rest.sql("SELECT status FROM bookings") == [("requested",)]


async def test_M_BKG_03_near_midnight(open_house: Restaurant) -> None:
    rest = open_house
    when = local(2, 23, 30)
    assert (await book(rest, when)).status_code == 201
    [(saved, label)] = rest.sql(
        "SELECT to_char(starts_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI'),"
        " to_char(starts_at AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM-DD HH24:MI') FROM bookings"
    )
    assert saved == when.astimezone(UTC).strftime("%Y-%m-%d %H:%M")
    assert saved.endswith("18:00"), "stored in UTC"
    assert label == when.strftime("%Y-%m-%d 23:30")
    out = (await (await rest.staff()).get("/api/staff/bookings")).json()
    assert out["timezone"] == "Asia/Kolkata"
    assert datetime.fromisoformat(out["bookings"][0]["starts_at"]) == when


RULES = Rules("Asia/Kolkata", 12 * 60, 25 * 60, (1,), 8, 90)  # closed on Mondays
NOW = datetime(2026, 7, 1, 6, tzinfo=UTC)


@pytest.mark.parametrize(
    ("when", "refused"),
    [
        ("2026-07-05 23:30", None),  # Sunday evening, until 01:00
        ("2026-07-05 23:45", "closed"),  # would stay past closing
        ("2026-07-06 00:15", "closed"),
        ("2026-07-06 13:00", "closed"),  # Monday
        ("2026-07-07 12:00", None),
        ("2026-07-07 11:59", "closed"),
    ],
)
def test_M_BKG_03_a_day_of_service_may_pass_midnight(when: str, refused: str | None) -> None:
    moment = datetime.fromisoformat(when).replace(tzinfo=INDIA).astimezone(UTC)
    assert check_time(RULES, moment, NOW) == refused


def test_the_hour_after_midnight_belongs_to_the_day_before() -> None:
    late = Rules("Asia/Kolkata", 18 * 60, 27 * 60, (1,), 8, 90)
    at_half_past_midnight = at(late, date(2026, 7, 5), 24 * 60 + 30)
    assert at_half_past_midnight == datetime(2026, 7, 5, 19, 0, tzinfo=UTC)
    assert check_time(late, at_half_past_midnight, NOW) is None, "Sunday night, though Monday"


def test_clocks_that_change() -> None:
    """India has no summer time, but a restaurant elsewhere may."""
    london = Rules("Europe/London", 12 * 60, 23 * 60, (), 8, 90)
    assert at(london, date(2026, 1, 10), 19 * 60).hour == 19
    assert at(london, date(2026, 7, 10), 19 * 60).hour == 18


async def test_the_guests_own_link(open_house: Restaurant) -> None:
    rest = open_house
    key = uuid.uuid4().hex
    body: dict[str, Any] = {"phone": "99999 00001", "name": "Asha Test"}
    first = await book(rest, local(2, 20), key=key, **body)
    again = await book(rest, local(2, 20), key=key, **body)
    token = first.json()["token"]
    assert again.json()["token"] == token, "sent twice, it is one booking"
    assert rest.sql("SELECT count(*) FROM bookings") == [(1,)]
    guest, staff = rest.browser(), await rest.staff()
    own = (await guest.get(f"/api/bookings/{token}")).json()
    assert (own["status"], own["party_size"], own["with_table"]) == ("requested", 2, True)
    assert "phone" not in own
    assert "name" not in own, "whoever finds the link learns no name"

    [b] = await listed(staff)
    url = f"/api/staff/bookings/{b['id']}/decide"
    assert (await staff.post(url, json={"status": "confirmed"})).status_code == 200
    assert (await staff.post(url, json={"status": "confirmed"})).status_code == 200
    assert (await staff.post(url, json={"status": "declined"})).json()["code"] == "booking_moved_on"
    assert (await guest.get(f"/api/bookings/{token}")).json()["status"] == "confirmed"
    for _ in range(2):
        gone = await guest.post(f"/api/bookings/{token}/cancel")
        assert gone.json()["status"] == "cancelled"
    assert (await book(rest, local(2, 20))).status_code == 201
    assert (await guest.get(f"/api/bookings/{token[:-3]}abc")).status_code == 404


async def test_a_link_opens_no_booking_of_another_restaurant(
    open_house: Restaurant, make_restaurant: Callable[[], Awaitable[Restaurant]]
) -> None:
    token = (await book(open_house, local(2, 20))).json()["token"]
    other = await make_restaurant()
    parsed = CookieToken.parse(token)
    assert parsed is not None
    forged = CookieToken(other.tenant_id, parsed.secret).value
    assert (await open_house.browser().get(f"/api/bookings/{token}")).status_code == 200
    for action in ("", "/cancel"):
        ask = open_house.browser().request(
            "POST" if action else "GET", f"/api/bookings/{forged}{action}"
        )
        assert (await ask).status_code == 404


async def test_names_and_numbers_are_stored_encrypted(
    open_house: Restaurant, settings: Settings
) -> None:
    rest = open_house
    assert (await book(rest, local(2, 20), phone=PHONE, name="Asha Test")).status_code == 201
    everything = ""
    for table in ("bookings", "audit_log", "stream_events", "idempotency_keys"):
        everything += str(rest.sql(f"SELECT to_jsonb(t) FROM {table} t"))
    for secret in ("Asha", PHONE[1:], PHONE.encode().hex()):
        assert secret not in everything
    staff = await rest.staff()
    [b] = await listed(staff)
    assert (b["name"], b["phone_masked"]) == ("Asha Test", "•••• 0001")
    assert PHONE not in str(b)
    shown = (await staff.get(f"/api/staff/bookings/{b['id']}/phone")).json()
    assert shown == {"phone": PHONE}
    assert rest.sql("SELECT count(*) FROM audit_log WHERE action = 'booking.phone_shown'") == [(1,)]


def test_the_key_can_be_replaced() -> None:
    from cryptography.fernet import Fernet

    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    before, after = Vault(old), Vault(f"{new},{old}")
    assert after.open(before.seal("Asha")) == "Asha"
    assert after.fingerprint("a", "b") == before.fingerprint("a", "b")
    assert before.fingerprint("a", "b") != before.fingerprint("ab", "")


async def test_limits_per_phone_and_per_address(open_house: Restaurant, settings: Settings) -> None:
    rest = open_house
    got = await asyncio.gather(*(book(rest, local(d, 20), phone=PHONE) for d in range(2, 8)))
    assert sorted(r.status_code for r in got) == [201] * 3 + [409] * 3
    async with serve(settings.model_copy(update={"rate_booking_ip_per_min": 2})) as url:
        rest.base_url = url
        codes = [(await book(rest, local(9, 20))).status_code for _ in range(4)]
    assert codes == [201, 201, 429, 429]


async def test_slots_show_what_is_free(open_house: Restaurant) -> None:
    rest = open_house
    rest.sql("UPDATE dining_tables SET active = (label = '4')")
    assert (await book(rest, local(2, 20))).status_code == 201
    url = f"/api/public/{rest.slug}/slots"
    got = await rest.browser().get(url, params={"day": local(2, 0).date().isoformat(), "party": 2})
    slots = {
        datetime.fromisoformat(s["starts_at"]).astimezone(INDIA).strftime("%H:%M"): s["free"]
        for s in got.json()["slots"]
    }
    assert next(iter(slots)) == "12:00"
    assert list(slots)[-1] == "23:30"
    assert [t for t, free in slots.items() if not free] == [
        "19:00",
        "19:30",
        "20:00",
        "20:30",
        "21:00",
    ]
    past = await rest.browser().get(url, params={"day": "2020-01-01", "party": 2})
    assert past.json()["slots"] == []


async def test_old_bookings_are_deleted(open_house: Restaurant, settings: Settings) -> None:
    rest = open_house
    for d in (2, 3, 4):
        assert (await book(rest, local(d, 20))).status_code == 201
    shift = (
        "UPDATE bookings SET starts_at = starts_at - make_interval(days => :n),"
        " ends_at = ends_at - make_interval(days => :n) WHERE starts_at ="
        " (SELECT {} FROM bookings)"
    )
    rest.sql(shift.format("min(starts_at)"), n=120)
    rest.sql(shift.format("max(starts_at)"), n=10)
    db = Database(settings)
    try:
        await tidy(db, rest.tenant_id, settings)
    finally:
        await db.close()
    left = rest.sql("SELECT status FROM bookings ORDER BY starts_at")
    assert left == [("expired",), ("requested",)]


async def test_the_owner_sets_the_rules(rest: Restaurant) -> None:
    owner, staff = await rest.staff("owner"), await rest.staff()
    rules = {
        "enabled": True,
        "opens_min": 660,
        "closes_min": 1440,
        "closed_weekdays": [2, 2],
        "max_party": 6,
        "stay_min": 60,
    }
    url = "/api/staff/booking-rules"
    assert (await staff.put(url, json=rules)).status_code == 403
    assert (await owner.put(url, json=rules)).status_code == 200
    public = (await rest.browser().get(f"/api/public/{rest.slug}/booking")).json()
    assert (public["enabled"], public["closed_weekdays"], public["max_party"]) == (True, [2], 6)
    bad = await owner.put(url, json={**rules, "closes_min": 690})
    assert bad.json()["code"] == "booking_hours"
    assert (await rest.browser().get("/api/public/nobody-here/booking")).status_code == 404


async def test_the_assistant_only_opens_the_form(
    open_house: Restaurant, brain: ScriptedBrain
) -> None:
    rest = open_house
    diner = await rest.diner()
    day = local(2, 0).date().isoformat()
    brain.will(
        route("booking"),
        calls(("offer_booking", {"party_size": 4, "day": day, "time": "20:00"})),
        "Here is the form. Staff will confirm.",
    )
    said = await say(diner, "A table for four the day after tomorrow at eight?")
    [card] = [e for e in said.events if e["kind"] == "booking"]
    assert (card["party"], card["day"], card["slug"]) == (4, day, rest.slug)
    assert datetime.fromisoformat(card["starts_at"]) == local(2, 20)
    assert rest.sql("SELECT count(*) FROM bookings") == [(0,)]
    [ask, _] = brain.asked_as("agent")
    assert f"{datetime.now(INDIA):%Y-%m-%d}" in ask.system, "it knows which day it is"

    seen: list[Any] = []

    def keep(ask: Any) -> str:
        seen.extend(results(ask))
        return "We are closed then."

    early = {"party_size": 4, "day": day, "time": "09:00"}
    brain.will(route("booking"), calls(("offer_booking", early)), keep)
    await say(diner, "or at nine in the morning?")
    assert "no bookings at that time" in seen[0]
