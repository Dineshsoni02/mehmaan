from __future__ import annotations

import asyncio
from typing import Any

import pytest

from restaurant import Restaurant


def dish(rest: Restaurant, **changes: Any) -> dict[str, Any]:
    category = rest.sql("SELECT id FROM menu_categories ORDER BY position LIMIT 1")[0][0]
    return {
        "category_id": str(category),
        "name_en": "Test dish",
        "name_hi": "परीक्षण",
        "price_paise": 12500,
        "diet": "veg",
        **changes,
    }


async def test_X_IDM_01_same_key_twice_has_one_effect_and_one_answer(rest: Restaurant) -> None:
    owner = await rest.staff("owner")
    first = await owner.post("/api/staff/menu/items", json=dish(rest), key="same-key-1")
    again = await owner.post("/api/staff/menu/items", json=dish(rest), key="same-key-1")
    assert (first.status_code, first.json()) == (again.status_code, again.json())
    assert first.status_code == 201
    assert again.headers["idempotent-replay"] == "true"
    assert rest.sql("SELECT count(*) FROM menu_items WHERE name_en = 'Test dish'") == [(1,)]
    assert rest.sql("SELECT count(*) FROM audit_log WHERE action = 'menu.item_created'") == [(1,)]


@pytest.mark.parametrize("attempt", range(3))
async def test_X_IDM_01_same_key_at_the_same_moment(rest: Restaurant, attempt: int) -> None:
    owner = await rest.staff("owner")
    answers = await asyncio.gather(
        *(owner.post("/api/staff/menu/items", json=dish(rest), key="race-key-1") for _ in range(8))
    )
    assert {a.status_code for a in answers} == {201}
    assert len({a.json()["id"] for a in answers}) == 1
    assert rest.sql("SELECT count(*) FROM menu_items WHERE name_en = 'Test dish'") == [(1,)]


async def test_idempotency_key_rules(rest: Restaurant) -> None:
    owner = await rest.staff("owner")
    url = "/api/staff/menu/items"
    missing = await owner.post(url, json=dish(rest), headers={"Idempotency-Key": ""})
    assert missing.json()["code"] == "idempotency_key_required"

    # A refused request does not burn its key: the corrected one goes through.
    assert (
        await owner.post(url, json=dish(rest, price_paise=-1), key="retry-me-1")
    ).status_code == 422
    assert (await owner.post(url, json=dish(rest), key="retry-me-1")).status_code == 201
    different = await owner.post(url, json=dish(rest, name_en="Other"), key="retry-me-1")
    assert different.json()["code"] == "idempotency_key_reused"

    # Keys belong to one person: someone else using the same text gets their own.
    staff = await rest.staff("staff")
    item = rest.items["Kulfi"]
    r = await staff.put(
        f"/api/staff/menu/items/{item}/stock", json={"in_stock": False}, key="retry-me-1"
    )
    assert r.status_code == 200


async def test_owner_edits_the_menu_and_staff_can_only_set_stock(rest: Restaurant) -> None:
    owner, staff, diner = await rest.staff("owner"), await rest.staff("staff"), await rest.diner()
    item = rest.items["Dal makhani"]
    changed = dish(rest, name_en="Dal makhani", price_paise=25500, allergens=["milk"])
    assert (await staff.put(f"/api/staff/menu/items/{item}", json=changed)).status_code == 403
    assert (await staff.post("/api/staff/menu/items", json=changed)).status_code == 403
    assert (await staff.post("/api/staff/tables", json={"label": "99"})).status_code == 403
    assert (await owner.put(f"/api/staff/menu/items/{item}", json=changed)).status_code == 200

    async def seen() -> dict[str, Any]:
        menu = (await diner.get("/api/diner/menu")).json()
        found: dict[str, Any] = next(i for i in menu["items"] if i["id"] == str(item))
        return found

    assert (await seen())["price_paise"] == 25500
    assert (await seen())["available"] is True
    stock = f"/api/staff/menu/items/{item}/stock"
    await staff.put(stock, json={"in_stock": False})
    assert (await seen())["available"] is False
    await staff.put(stock, json={"in_stock": True, "stock_count": 3})
    assert ((await seen())["available"], (await seen())["portions_left"]) == (True, 3)
    await staff.put(stock, json={"in_stock": True, "stock_count": 0})
    assert (await seen())["available"] is False
    await owner.put(f"/api/staff/menu/items/{item}", json={**changed, "archived": True})
    menu = (await diner.get("/api/diner/menu")).json()
    assert str(item) not in {i["id"] for i in menu["items"]}


async def test_empty_allergen_field_is_not_the_same_as_none_declared(rest: Restaurant) -> None:
    diner = await rest.diner()
    items = {i["name_en"]: i for i in (await diner.get("/api/diner/menu")).json()["items"]}
    assert items["Kulfi"]["allergens"] is None
    assert items["Chicken curry"]["allergens"] == []
    assert items["Butter naan"]["allergens"] == ["gluten", "milk"]


@pytest.mark.parametrize("price", [12.5, "125", -1, 10_000_001, True, None])
async def test_prices_are_whole_paise(rest: Restaurant, price: object) -> None:
    owner = await rest.staff("owner")
    r = await owner.post("/api/staff/menu/items", json=dish(rest, price_paise=price))
    assert r.status_code == 422


async def test_tables_and_their_codes(rest: Restaurant) -> None:
    owner = await rest.staff("owner")
    assert len((await owner.get("/api/staff/tables")).json()) == 12
    made = (await owner.post("/api/staff/tables", json={"label": "Terrace 1", "seats": 6})).json()
    taken = await owner.post("/api/staff/tables", json={"label": "Terrace 1"})
    assert taken.json()["code"] == "label_taken"
    token = made["link"].rsplit("/", 1)[1]
    assert (
        await rest.browser().post("/api/diner/session", json={"token": token})
    ).status_code == 200
    qr = await owner.get(f"/api/staff/tables/{made['id']}/qr.svg")
    assert qr.headers["content-type"] == "image/svg+xml"
    assert "<svg" in qr.text
    await owner.put(f"/api/staff/tables/{made['id']}", json={"label": "Terrace 1", "active": False})
    assert (
        await rest.browser().post("/api/diner/session", json={"token": token})
    ).status_code == 403


async def test_audit_log_is_append_only_for_the_app(rest: Restaurant, settings: Any) -> None:
    import psycopg

    await rest.staff()
    url = settings.database_url.get_secret_value()
    async with await psycopg.AsyncConnection.connect(url) as conn:
        for statement in ("DELETE FROM audit_log", "UPDATE audit_log SET action = 'x'"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                await conn.execute(statement)
            await conn.rollback()
