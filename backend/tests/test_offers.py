"""Offers: only code decides what one is worth."""

from __future__ import annotations

import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.models import Offer
from app.money import PricedLine, totals
from app.offers import worth
from restaurant import Restaurant, fill, make_offer, send

NOW = datetime(2027, 1, 1, 12, tzinfo=UTC)
CURRY, SWEETS = uuid.uuid4(), uuid.uuid4()
LINES = [(CURRY, 40000), (SWEETS, 10000)]


def offer(**values: Any) -> Offer:
    return Offer(
        **{
            "percent_bp": None,
            "amount_paise": None,
            "max_discount_paise": None,
            "min_subtotal_paise": 0,
            "category_id": None,
            "starts_at": NOW - timedelta(days=1),
            "ends_at": NOW + timedelta(days=1),
            "active": True,
            **values,
        }
    )


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({"percent_bp": 1000}, (5000, None)),
        ({"amount_paise": 7500}, (7500, None)),
        ({"percent_bp": 1000, "category_id": SWEETS}, (1000, None)),
        ({"percent_bp": 5000, "max_discount_paise": 6000}, (6000, None)),
        ({"amount_paise": 20000, "category_id": SWEETS}, (10000, None)),
        ({"percent_bp": 1000, "min_subtotal_paise": 50000}, (5000, None)),
        ({"percent_bp": 1000, "min_subtotal_paise": 50001}, (0, "below_minimum")),
        ({"percent_bp": 1000, "category_id": uuid.uuid4()}, (0, "not_applicable")),
        ({"percent_bp": 1000, "ends_at": NOW}, (0, "expired")),
        ({"percent_bp": 1000, "starts_at": NOW + timedelta(seconds=1)}, (0, "expired")),
        ({"percent_bp": 1000, "active": False}, (0, "expired")),
    ],
)
def test_M_MON_04_only_a_valid_offer_takes_something_off(
    values: dict[str, Any], expected: tuple[int, str | None]
) -> None:
    assert worth(offer(**values), LINES, NOW) == expected


@pytest.mark.parametrize("seed", range(200))
def test_a_discounted_total_still_adds_up(seed: int) -> None:
    dice = random.Random(seed)
    lines = [
        PricedLine(dice.randint(0, 500_000), dice.randint(1, 20), dice.choice([0, 500, 1200, 1800]))
        for _ in range(dice.randint(1, 8))
    ]
    subtotal = sum(x.total_paise for x in lines)
    discount = dice.choice([0, subtotal, dice.randint(0, subtotal)])
    t, full = totals(lines, discount), totals(lines)
    assert t.total_paise == (
        t.subtotal_paise - t.discount_paise + t.cgst_paise + t.sgst_paise + t.round_off_paise
    )
    assert t.total_paise % 100 == 0
    assert 0 <= t.total_paise <= full.total_paise
    assert 0 <= t.cgst_paise <= full.cgst_paise


async def test_M_MON_04_an_offer_from_the_cart_to_the_bill(rest: Restaurant) -> None:
    diner = await rest.diner()
    tenth = make_offer(rest, name_en="A tenth off", percent_bp=1000, min_subtotal_paise=40000)
    plain = (await fill(diner, rest, {"Dal makhani": 1}))["totals"]

    cart = (await diner.put("/api/diner/cart/offer", json={"offer_id": tenth})).json()
    assert cart["offer"]["problem"] == "below_minimum"
    assert cart["totals"] == plain, "no change until it is earned"

    cart = await fill(diner, rest, {"Dal makhani": 2})
    assert cart["offer"]["problem"] is None
    assert cart["totals"]["discount_paise"] == 4800
    # 480.00 - 48.00 = 432.00, and 5% of that is 21.60. 453.60 is rounded to 454.
    assert cart["totals"]["total_paise"] == 45400

    made = (await send(diner, cart)).json()
    assert made["offer_name_en"] == "A tenth off"
    assert made["totals"] == cart["totals"]
    # A later change by the owner does not reach the order.
    rest.sql("UPDATE offers SET percent_bp = 5000")
    [again] = (await diner.get("/api/diner/orders")).json()["orders"]
    assert again["totals"] == cart["totals"]


async def test_M_MON_04_an_offer_that_ends_before_the_tap(rest: Restaurant) -> None:
    diner = await rest.diner()
    half = make_offer(rest, percent_bp=5000)
    await fill(diner, rest, {"Dal makhani": 1})
    cart = (await diner.put("/api/diner/cart/offer", json={"offer_id": half})).json()
    rest.sql("UPDATE offers SET ends_at = now()")
    late = await send(diner, cart)
    assert (late.status_code, late.json()["code"]) == (409, "price_changed")
    assert rest.sql("SELECT count(*) FROM orders") == [(0,)]
    shown = (await diner.get("/api/diner/cart")).json()
    assert shown["offer"]["problem"] == "expired"
    assert (await send(diner, shown)).json()["offer_name_en"] is None


async def test_only_running_offers_reach_a_phone(rest: Restaurant) -> None:
    diner = await rest.diner()
    now = datetime.now(UTC)
    runs = make_offer(rest, percent_bp=1000)
    ended = make_offer(rest, percent_bp=1000, ends_at=now - timedelta(minutes=1))
    later = make_offer(rest, percent_bp=1000, starts_at=now + timedelta(minutes=30))
    off = make_offer(rest, percent_bp=1000, active=False)
    assert [o["id"] for o in (await diner.get("/api/diner/offers")).json()] == [runs]
    for hidden in (ended, later, off):
        response = await diner.put("/api/diner/cart/offer", json={"offer_id": hidden})
        assert response.status_code == 404
    sneaky = {"offer_id": runs, "percent_bp": 10000}
    assert (await diner.put("/api/diner/cart/offer", json=sneaky)).status_code == 422
    assert (await diner.put("/api/diner/cart/offer", json={"offer_id": runs})).status_code == 200
    gone = (await diner.put("/api/diner/cart/offer", json={"offer_id": None})).json()
    assert gone["offer"] is None


async def test_the_owner_makes_offers_and_house_rules(rest: Restaurant) -> None:
    owner, staff = await rest.staff("owner"), await rest.staff()
    body = {
        "name_en": "Lunch",
        "name_hi": "दोपहर",
        "percent_bp": 1500,
        "starts_at": "2027-01-01T00:00:00+05:30",
        "ends_at": "2027-02-01T00:00:00+05:30",
    }
    assert (await staff.post("/api/staff/offers", json=body)).status_code == 403
    for bad in (
        {"amount_paise": 100},  # both kinds
        {"percent_bp": None},  # neither
        {"percent_bp": 10001},
        {"percent_bp": 12.5},
        {"ends_at": "2026-01-01T00:00:00Z"},
        {"starts_at": "2027-01-01T00:00:00"},  # no time zone
    ):
        response = await owner.post("/api/staff/offers", json={**body, **bad})
        assert response.status_code == 422, bad
    made = (await owner.post("/api/staff/offers", json=body)).json()
    changed = await owner.put(f"/api/staff/offers/{made['id']}", json={**body, "active": False})
    assert changed.json()["active"] is False
    assert [o["id"] for o in (await staff.get("/api/staff/offers")).json()] == [made["id"]]

    policies = {
        "policies": [{"title_en": "Dogs", "title_hi": "कुत्ते", "body_en": "Yes", "body_hi": "हाँ"}]
    }
    assert (await staff.put("/api/staff/policies", json=policies)).status_code == 403
    assert (await owner.put("/api/staff/policies", json=policies)).status_code == 200
    assert (await staff.get("/api/staff/policies")).json() == policies
    actions = {a for (a,) in rest.sql("SELECT action FROM audit_log")}
    assert {"offer.created", "offer.updated", "policies.updated"} <= actions
