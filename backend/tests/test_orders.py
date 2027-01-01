from __future__ import annotations

import asyncio
import itertools
from typing import Any

import pytest

from app.config import Settings
from app.db import Database
from app.order_states import Actor, State, allowed
from app.worker import run_once
from restaurant import Browser, Restaurant, fill, move, order, send

ALLOWED = {
    ("awaiting_staff", "accepted", "staff"),
    ("awaiting_staff", "rejected", "staff"),
    ("awaiting_staff", "rejected", "system"),
    ("awaiting_staff", "cancelled", "diner"),
    ("accepted", "preparing", "staff"),
    ("preparing", "ready", "staff"),
    ("ready", "served", "staff"),
    ("accepted", "cancelled", "staff"),
    ("preparing", "cancelled", "staff"),
}


@pytest.mark.parametrize("actor", list(Actor))
@pytest.mark.parametrize(("before", "after"), list(itertools.product(State, State)))
def test_M_ORD_01_only_the_transitions_in_the_plan(
    before: State, after: State, actor: Actor
) -> None:
    assert allowed(before, after, actor) == ((before, after, actor) in ALLOWED)


async def test_M_ORD_01_the_api_enforces_the_same_table(rest: Restaurant) -> None:
    staff, diner = await rest.staff(), await rest.diner()
    o = await order(diner, rest, {"Dal makhani": 1})
    reasons = {"rejected": "other", "cancelled": "other"}
    for before, after in itertools.product(State, State):
        reason = "x" if before in reasons else None
        rest.sql("UPDATE orders SET state = :s, close_reason = :r", s=str(before), r=reason)
        response = await move(staff, o["id"], after, reasons.get(after))
        if before == after:
            assert (response.status_code, response.json()["changed"]) == (200, False)
        elif (before, after, "staff") in ALLOWED:
            assert (response.status_code, response.json()["changed"]) == (200, True)
        else:
            assert response.status_code == 409, (before, after)
            assert response.json()["state"] == before
            assert rest.sql("SELECT state FROM orders") == [(str(before),)]


async def board(staff: Browser) -> list[dict[str, Any]]:
    orders: list[dict[str, Any]] = (await staff.get("/api/staff/board")).json()["orders"]
    return orders


async def test_M_ORD_02_submitted_cart_waits_for_staff_on_the_board(rest: Restaurant) -> None:
    staff, diner = await rest.staff(), await rest.diner("7")
    cart = await fill(diner, rest, {"Butter naan": 2, "Dal makhani": 1})
    assert await board(staff) == []
    o = (await send(diner, cart)).json()
    assert o["state"] == "awaiting_staff"
    assert o["totals"] == cart["totals"]
    [shown] = await board(staff)
    assert (shown["id"], shown["table"], shown["state"]) == (o["id"], "7", "awaiting_staff")
    assert [(x["name_en"], x["quantity"]) for x in shown["lines"]] == [
        ("Butter naan", 2),
        ("Dal makhani", 1),
    ]
    assert (await diner.get("/api/diner/cart")).json()["lines"] == []
    for to in ("accepted", "preparing", "ready", "served"):
        assert (await move(staff, o["id"], to)).json()["order"]["state"] == to
    assert rest.sql("SELECT from_state, to_state, actor_type FROM order_events ORDER BY at") == [
        (None, "awaiting_staff", "diner"),
        ("awaiting_staff", "accepted", "staff"),
        ("accepted", "preparing", "staff"),
        ("preparing", "ready", "staff"),
        ("ready", "served", "staff"),
    ]


@pytest.mark.parametrize("attempt", range(3))
async def test_M_ORD_03_double_submit_creates_one_order(rest: Restaurant, attempt: int) -> None:
    """Ten taps at once, each with its own idempotency key, so this exercises the cart's
    own protection and not only the general one."""
    diner = await rest.diner()
    cart = await fill(diner, rest, {"Kulfi": 2})
    answers = await asyncio.gather(*(send(diner, cart) for _ in range(10)))
    assert {a.status_code for a in answers} == {201}
    assert len({a.json()["id"] for a in answers}) == 1
    assert rest.sql("SELECT count(*) FROM orders") == [(1,)]
    assert rest.sql("SELECT stock_count FROM menu_items WHERE name_en = 'Kulfi'") == [(4,)]


async def test_M_ORD_03_retry_after_a_lost_answer(rest: Restaurant) -> None:
    """The phone gives up waiting; the server finishes; the phone sends again."""
    diner = await rest.diner()
    cart = await fill(diner, rest, {"Kulfi": 1})
    task = asyncio.create_task(send(diner, cart))
    await asyncio.sleep(0.004)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    again = await send(diner, cart)
    assert again.status_code == 201
    assert rest.sql("SELECT id::text FROM orders") == [(again.json()["id"],)]
    # Even much later, when a new cart has been started.
    await fill(diner, rest, {"Masala chai": 1})
    assert (await send(diner, cart)).json()["id"] == again.json()["id"]


@pytest.mark.parametrize(
    "how", ["switched_off", "count_zero", "count_low", "hidden", "option_gone"]
)
async def test_M_ORD_04_dish_runs_out_between_add_and_submit(rest: Restaurant, how: str) -> None:
    diner = await rest.diner()
    cart = await fill(diner, rest, {"Paneer tikka": 3, "Dal makhani": 1})
    change = {
        "switched_off": "UPDATE menu_items SET in_stock = false",
        "count_zero": "UPDATE menu_items SET stock_count = 0",
        "count_low": "UPDATE menu_items SET stock_count = 2",
        "hidden": "UPDATE menu_items SET archived = true",
    }.get(how)
    if change:
        rest.sql(change + " WHERE name_en = 'Paneer tikka'")
    else:
        rest.sql("UPDATE menu_options SET in_stock = false WHERE name_en = 'Mild'")
    response = await send(diner, cart)
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "items_unavailable"
    assert [i["name_en"] for i in body["items"]] == ["Paneer tikka"]
    if how == "count_low":
        assert body["items"][0]["left"] == 2
    assert rest.sql("SELECT count(*) FROM orders") == [(0,)]
    # The cart is still there, with the problem marked, and works once it is fixed.
    lines = (await diner.get("/api/diner/cart")).json()["lines"]
    assert [x["available"] for x in lines] == [False, True]
    fixed = (
        await diner.put(
            "/api/diner/cart/lines",
            json={
                "menu_item_id": lines[0]["menu_item_id"],
                "option_ids": lines[0]["option_ids"],
                "quantity": 0,
            },
        )
    ).json()
    assert (await send(diner, fixed)).status_code == 201


@pytest.mark.parametrize("attempt", range(5))
async def test_M_ORD_05_last_portion_goes_to_one_of_two(rest: Restaurant, attempt: int) -> None:
    rest.sql("UPDATE menu_items SET stock_count = 1 WHERE name_en = 'Kulfi'")
    one, two = await rest.diner("1"), await rest.diner("2")
    carts = [await fill(d, rest, {"Kulfi": 1}) for d in (one, two)]
    answers = await asyncio.gather(send(one, carts[0]), send(two, carts[1]))
    assert sorted(a.status_code for a in answers) == [201, 409]
    loser = next(a for a in answers if a.status_code == 409)
    assert loser.json()["items"][0]["name_en"] == "Kulfi"
    assert rest.sql("SELECT stock_count FROM menu_items WHERE name_en = 'Kulfi'") == [(0,)]


async def test_M_ORD_05_many_tables_with_shared_dishes_never_deadlock_or_oversell(
    rest: Restaurant,
) -> None:
    """Carts list the same dishes in opposite orders, the classic way to deadlock."""
    rest.sql(
        "UPDATE menu_items SET stock_count = 5 WHERE name_en IN ('Kulfi', 'Mutton rogan josh')"
    )
    diners = [await rest.diner(str(n)) for n in range(1, 11)]
    pair = ["Kulfi", "Mutton rogan josh"]
    carts = [
        await fill(d, rest, dict.fromkeys(pair if k % 2 else pair[::-1], 1))
        for k, d in enumerate(diners)
    ]
    answers = await asyncio.gather(*(send(d, c) for d, c in zip(diners, carts, strict=True)))
    assert sorted(a.status_code for a in answers) == [201] * 5 + [409] * 5
    assert rest.sql("SELECT min(stock_count), max(stock_count) FROM menu_items") == [(0, 15)]
    numbers = [n for (n,) in rest.sql("SELECT number FROM orders ORDER BY number")]
    assert numbers == [1, 2, 3, 4, 5]


async def test_M_ORD_06_diner_cancels_freely_before_acceptance_only(rest: Restaurant) -> None:
    """The second half of M-ORD-06, an approval after acceptance, belongs to M4. Until
    then the answer is "ask staff"."""
    staff, diner = await rest.staff(), await rest.diner()
    o = await order(diner, rest, {"Kulfi": 2})
    url = f"/api/diner/orders/{o['id']}/cancel"
    cancelled = (await diner.post(url)).json()
    assert (cancelled["state"], cancelled["close_reason"]) == ("cancelled", "diner_cancelled")
    assert (await diner.post(url)).status_code == 200, "cancelling twice is harmless"
    assert rest.sql("SELECT stock_count FROM menu_items WHERE name_en = 'Kulfi'") == [(6,)]

    o = await order(diner, rest, {"Kulfi": 2})
    # Accepted, staff are asked instead: see test_approvals.py. Once ready, it is too late.
    for state in ("accepted", "preparing", "ready", "served"):
        await move(staff, o["id"], state)
        if state in ("accepted", "preparing"):
            continue
        refused = await diner.post(f"/api/diner/orders/{o['id']}/cancel")
        assert (refused.status_code, refused.json()["code"]) == (409, "ask_staff")
        assert rest.sql("SELECT state FROM orders WHERE number = 2") == [(state,)]


async def test_M_ORD_06_staff_cancel_an_accepted_order_and_it_is_audited(rest: Restaurant) -> None:
    staff, diner = await rest.staff(), await rest.diner()
    o = await order(diner, rest, {"Kulfi": 1})
    await move(staff, o["id"], "accepted")
    assert (await move(staff, o["id"], "cancelled")).json()["code"] == "reason_needed"
    done = await move(staff, o["id"], "cancelled", "diner_asked")
    assert done.json()["order"]["close_reason"] == "diner_asked"
    [(actor, detail)] = rest.sql(
        "SELECT actor_type, detail FROM audit_log WHERE action = 'order.cancelled'"
    )
    assert (actor, detail["reason"], detail["before"]) == ("staff", "diner_asked", "accepted")
    assert rest.sql("SELECT stock_count FROM menu_items WHERE name_en = 'Kulfi'") == [(6,)]

    # Once cooking has started, the portion is gone.
    o = await order(diner, rest, {"Kulfi": 1})
    for to in ("accepted", "preparing"):
        await move(staff, o["id"], to)
    await move(staff, o["id"], "cancelled", "mistake")
    assert rest.sql("SELECT stock_count FROM menu_items WHERE name_en = 'Kulfi'") == [(5,)]


@pytest.mark.parametrize("attempt", range(5))
async def test_cancel_and_accept_at_the_same_moment_have_one_winner(
    rest: Restaurant, attempt: int
) -> None:
    staff, diner = await rest.staff(), await rest.diner()
    o = await order(diner, rest, {"Dal makhani": 1})
    cancel, accept = await asyncio.gather(
        diner.post(f"/api/diner/orders/{o['id']}/cancel"), move(staff, o["id"], "accepted")
    )
    [(state,)] = rest.sql("SELECT state FROM orders")
    if cancel.status_code == 200:
        assert (accept.status_code, state) == (409, "cancelled")
    else:  # staff were first, so now the guest's wish is a question to them
        assert (cancel.status_code, accept.status_code, state) == (202, 200, "accepted")
        assert rest.sql("SELECT status FROM approvals") == [("pending",)]


async def test_M_ORD_07_unanswered_order_times_out(rest: Restaurant, settings: Settings) -> None:
    diner = await rest.diner()
    o = await order(diner, rest, {"Kulfi": 2})
    fresh = await order(diner, rest, {"Dal makhani": 1})
    rest.sql("UPDATE orders SET expires_at = now() - interval '1 second' WHERE number = 1")
    db = Database(settings)
    try:
        # Two workers at once, as during a rolling restart.
        await asyncio.gather(*(run_once(db, settings, with_tidy=False) for _ in range(2)))
    finally:
        await db.close()
    orders = {x["id"]: x for x in (await diner.get("/api/diner/orders")).json()["orders"]}
    assert (orders[o["id"]]["state"], orders[o["id"]]["close_reason"]) == ("rejected", "timed_out")
    assert orders[fresh["id"]]["state"] == "awaiting_staff"
    assert rest.sql("SELECT stock_count FROM menu_items WHERE name_en = 'Kulfi'") == [(6,)]
    assert rest.sql("SELECT count(*) FROM order_events WHERE reason = 'timed_out'") == [(1,)]
    late = await move(await rest.staff(), o["id"], "accepted")
    assert (late.status_code, late.json()["state"]) == (409, "rejected")


async def test_M_ORD_08_second_round_belongs_to_the_same_visit(rest: Restaurant) -> None:
    diner, friend = await rest.diner("4"), await rest.diner("4")
    first = await order(diner, rest, {"Dal makhani": 1})
    second = await order(friend, rest, {"Masala chai": 2})
    assert (first["round"], second["round"]) == (1, 2)
    assert rest.sql("SELECT count(DISTINCT table_session_id), count(*) FROM orders") == [(1, 2)]
    seen = (await diner.get("/api/diner/orders")).json()
    assert [(x["round"], x["mine"]) for x in seen["orders"]] == [(2, False), (1, True)]
    assert seen["table_total_paise"] == sum(x["totals"]["total_paise"] for x in seen["orders"])


@pytest.mark.parametrize("attempt", range(5))
async def test_M_ORD_09_two_staff_accept_at_once(rest: Restaurant, attempt: int) -> None:
    one, two, diner = await rest.staff("staff"), await rest.staff("staff2"), await rest.diner()
    o = await order(diner, rest, {"Dal makhani": 1})
    answers = await asyncio.gather(move(one, o["id"], "accepted"), move(two, o["id"], "accepted"))
    assert [a.status_code for a in answers] == [200, 200]
    assert sorted(a.json()["changed"] for a in answers) == [False, True]
    assert all(a.json()["order"]["state"] == "accepted" for a in answers)
    assert rest.sql("SELECT count(*) FROM order_events WHERE to_state = 'accepted'") == [(1,)]
    assert rest.sql("SELECT count(*) FROM audit_log WHERE action = 'order.accepted'") == [(1,)]


async def test_M_ORD_10_large_orders_are_flagged(rest: Restaurant) -> None:
    owner = await rest.staff("owner")
    limits = {"accept_timeout_s": 300, "flag_items": 5, "flag_value_paise": 100_000}
    limits |= {"approval_timeout_s": 600, "goodwill_limit_paise": 0, "high_value_paise": 500000}
    assert (await (await rest.staff()).put("/api/staff/settings", json=limits)).status_code == 403
    assert (await owner.put("/api/staff/settings", json=limits)).status_code == 200
    diner = await rest.diner()
    await order(diner, rest, {"Tandoori roti": 5})  # at the limit
    await order(diner, rest, {"Tandoori roti": 6})
    await order(diner, rest, {"Mutton rogan josh": 3})  # 1,323 rupees
    flags = {o["number"]: o["flags"] for o in await board(owner)}
    assert flags == {1: [], 2: ["many_items"], 3: ["high_value"]}
    # The diner is not told that their order looks suspicious.
    seen = (await diner.get("/api/diner/orders")).json()["orders"]
    assert all(o["flags"] == [] for o in seen)


async def test_M_MON_03_later_price_changes_do_not_reach_an_order(rest: Restaurant) -> None:
    staff, diner = await rest.staff(), await rest.diner()
    o = await order(diner, rest, {"Dal makhani": 2})
    rest.sql(
        "UPDATE menu_items SET price_paise = 99900, name_en = 'X' WHERE name_en = 'Dal makhani'"
    )
    [now] = (await diner.get("/api/diner/orders")).json()["orders"]
    assert now["lines"] == o["lines"]
    assert now["totals"] == o["totals"]
    assert (now["lines"][0]["name_en"], now["lines"][0]["unit_price_paise"]) == (
        "Dal makhani",
        24000,
    )
    await move(staff, o["id"], "accepted")
    assert (await board(staff))[0]["totals"] == o["totals"]


async def test_price_change_before_submit_is_shown_first(rest: Restaurant) -> None:
    diner = await rest.diner()
    cart = await fill(diner, rest, {"Dal makhani": 1})
    rest.sql("UPDATE menu_items SET price_paise = 30000 WHERE name_en = 'Dal makhani'")
    refused = await send(diner, cart)
    assert (refused.status_code, refused.json()["code"]) == (409, "price_changed")
    fresh = (await diner.get("/api/diner/cart")).json()
    assert fresh["totals"]["total_paise"] == refused.json()["total_paise"] == 31500
    assert (await send(diner, fresh)).status_code == 201


async def test_cart_rules(rest: Restaurant) -> None:
    diner = await rest.diner()
    url = "/api/diner/cart/lines"
    tikka = str(rest.items["Paneer tikka"])
    no_option = await diner.put(url, json={"menu_item_id": tikka, "quantity": 1})
    assert no_option.json()["code"] == "choose_options"
    for quantity in (51, -1, 1.5, "2"):
        bad = {"menu_item_id": str(rest.items["Dal makhani"]), "quantity": quantity}
        assert (await diner.put(url, json=bad)).status_code == 422

    await fill(diner, rest, {"Butter naan": 1}, options=["Extra butter"])
    cart = await fill(diner, rest, {"Butter naan": 2})
    assert [(x["quantity"], x["unit_price_paise"]) for x in cart["lines"]] == [(1, 7500), (2, 5500)]

    old = dict(cart)
    newer = await fill(diner, rest, {"Dal makhani": 1})
    assert newer["version"] > old["version"]
    assert (await send(diner, old)).json()["code"] == "cart_changed"
    for name in ("Butter naan", "Dal makhani"):
        newer = await fill(diner, rest, {name: 0})
    newer = await fill(diner, rest, {"Butter naan": 0}, options=["Extra butter"])
    assert (await send(diner, newer)).json()["code"] == "cart_empty"


async def test_a_table_cannot_pile_up_unanswered_orders(rest: Restaurant) -> None:
    diner = await rest.diner()
    for _ in range(3):
        await order(diner, rest, {"Masala chai": 1})
    response = await send(diner, await fill(diner, rest, {"Masala chai": 1}))
    assert response.json()["code"] == "too_many_waiting"


async def test_M_TBL_02_one_table_cannot_touch_another(rest: Restaurant) -> None:
    four, five = await rest.diner("4"), await rest.diner("5")
    o = await order(five, rest, {"Dal makhani": 1})
    cart = await fill(five, rest, {"Kulfi": 1})
    assert (await four.get("/api/diner/orders")).json()["orders"] == []
    assert (await four.get("/api/diner/cart")).json()["lines"] == []
    assert (await four.post(f"/api/diner/orders/{o['id']}/cancel")).status_code == 404
    assert (await send(four, cart)).status_code == 404
    assert rest.sql("SELECT state FROM orders") == [("awaiting_staff",)]
    # Same table, another phone: may look, may not cancel or send someone else's cart.
    friend = await rest.diner("5")
    assert (await friend.post(f"/api/diner/orders/{o['id']}/cancel")).status_code == 403
    assert (await send(friend, cart)).status_code == 404
    assert (await send(five, cart)).status_code == 201


async def test_clearing_a_table_ends_the_visit(rest: Restaurant) -> None:
    staff, diner = await rest.staff(), await rest.diner("4")
    o = await order(diner, rest, {"Dal makhani": 1})
    url = f"/api/staff/tables/{rest.tables['4']}/clear"
    assert (await staff.post(url)).json()["code"] == "table_busy"
    for to in ("accepted", "preparing", "ready", "served"):
        await move(staff, o["id"], to)
    [visit] = (await staff.get("/api/staff/visits")).json()
    assert (visit["rounds"], visit["unfinished"], visit["total_paise"]) == (1, 0, 25200)
    assert (await staff.post(url)).json() == {"cleared": True}
    assert (await staff.post(url)).json() == {"cleared": False}
    assert (await diner.get("/api/diner/orders")).status_code == 401
    newcomers = await rest.diner("4")
    assert (await newcomers.get("/api/diner/orders")).json()["orders"] == []


async def test_acknowledging_silences_but_does_not_accept(rest: Restaurant) -> None:
    staff, diner = await rest.staff(), await rest.diner()
    o = await order(diner, rest, {"Dal makhani": 1})
    done = await staff.post("/api/staff/board/acknowledge", json={"order_ids": [o["id"]]})
    assert done.json() == {"acknowledged": 1}
    [shown] = await board(staff)
    assert shown["acknowledged_at"]
    assert shown["state"] == "awaiting_staff"
