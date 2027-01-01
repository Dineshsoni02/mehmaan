"""Tenant isolation: in code, and in the database when the code is wrong."""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, text

from app.config import Settings
from app.db import Database, UnsafeDatabaseRoleError
from app.main import create_app
from app.models import Base, MenuItem
from conftest import serve
from restaurant import Browser, Restaurant, make_offer, move, order

MakeRestaurant = Callable[[], Awaitable[Restaurant]]

NO_SESSION_NEEDED = {
    ("POST", "/api/staff/login"),
    ("POST", "/api/diner/session"),
    ("GET", "/api/public/{slug}/booking"),
    ("GET", "/api/public/{slug}/slots"),
    ("POST", "/api/public/{slug}/bookings"),
    ("GET", "/api/bookings/{booking_token}"),
    ("POST", "/api/bookings/{booking_token}/cancel"),
}


def api_routes(settings: Settings) -> list[tuple[str, str]]:
    """Every route of the real app, so a new endpoint cannot be forgotten here."""
    schema = create_app(settings).openapi()
    return [
        (method.upper(), path)
        for path, methods in schema["paths"].items()
        if path.startswith("/api/")
        for method in methods
    ]


def sample_ids(r: Restaurant) -> dict[str, uuid.UUID]:
    """A real ID of restaurant `r` for every path parameter the API has."""

    def first(table: str) -> uuid.UUID:
        rows = r.sql(f"SELECT id FROM {table} LIMIT 1")
        return rows[0][0] if rows else uuid.uuid4()

    return {
        "item_id": r.items["Dal makhani"],
        "table_id": r.tables["4"],
        "order_id": first("orders"),
        "offer_id": first("offers"),
        "ticket_id": first("tickets"),
        "approval_id": first("approvals"),
        "booking_id": first("bookings"),
    }


def valid_body(path: str, r: Restaurant) -> dict[str, Any] | None:
    """A body that would be accepted, so a refusal can only be about ownership."""
    category = r.sql("SELECT category_id FROM menu_items LIMIT 1")[0][0]
    item = {
        "category_id": str(category),
        "name_en": "X",
        "name_hi": "X",
        "price_paise": 100,
        "diet": "veg",
    }
    bodies: dict[str, dict[str, Any]] = {
        "/api/staff/menu/items/{item_id}": item,
        "/api/staff/menu/items/{item_id}/stock": {"in_stock": False},
        "/api/staff/tables/{table_id}": {"label": "X", "seats": 2},
        "/api/staff/orders/{order_id}/move": {"to": "accepted"},
        "/api/staff/bookings/{booking_id}/decide": {"status": "confirmed"},
        "/api/staff/approvals/{approval_id}/decide": {
            "approve": True,
            "args_hash": "0" * 64,  # of its own restaurant, this would be a 409
        },
        "/api/staff/offers/{offer_id}": {
            "name_en": "X",
            "name_hi": "X",
            "percent_bp": 10000,
            "starts_at": "2020-01-01T00:00:00Z",
            "ends_at": "2040-01-01T00:00:00Z",
        },
    }
    return bodies.get(path)


async def test_X_TEN_01_every_endpoint_refuses_another_tenants_ids(
    make_restaurant: MakeRestaurant, settings: Settings
) -> None:
    a, b = await make_restaurant(), await make_restaurant()
    guest = await b.diner()
    placed = await order(guest, b, {"Dal makhani": 1})
    await move(await b.staff(), placed["id"], "accepted")
    assert (await guest.post(f"/api/diner/orders/{placed['id']}/cancel")).status_code == 202
    await book(b)
    make_offer(b, percent_bp=1000)
    assert (await guest.post("/api/diner/chat/person")).status_code == 200
    ids = sample_ids(b)
    before = snapshot(b)
    checked = 0
    for client in (await a.staff("owner"), await a.diner()):
        for method, path in api_routes(settings):
            params = re.findall(r"{(\w+)}", path)
            # Public by design. That a booking's link opens no other is tested with bookings.
            if not params or (method, path) in NO_SESSION_NEEDED:
                continue
            url = path
            for name in params:
                assert name in ids, f"add a sample ID for {name} to this test"
                url = url.replace(f"{{{name}}}", str(ids[name]))
            # The body is valid in A, so only the ID in the path is foreign.
            response = await client.request(method, url, json=valid_body(path, a))
            assert response.status_code in (401, 403, 404), (method, path, response.text)
            assert str(b.tenant_id) not in response.text
            assert b.slug not in response.text
            checked += 1
    assert checked >= 8
    assert snapshot(b) == before, "nothing of B may change"


async def test_X_TEN_01_lists_and_bodies_never_contain_another_tenant(
    make_restaurant: MakeRestaurant, settings: Settings
) -> None:
    a, b = await make_restaurant(), await make_restaurant()
    guest = await b.diner()
    theirs = await order(guest, b, {"Dal makhani": 1})
    offer = make_offer(b, percent_bp=1000)
    await guest.post("/api/diner/chat/person")
    foreign = {str(i) for i in (*b.items.values(), *b.tables.values(), b.tenant_id)}
    foreign |= {b.slug, theirs["id"], offer}
    foreign |= {str(row[0]) for row in b.sql("SELECT id FROM tickets")}
    owner, diner = await a.staff("owner"), await a.diner()
    for method, path in api_routes(settings):
        if method != "GET" or "{" in path or path.endswith("/stream"):
            continue
        client = diner if path.startswith("/api/diner") else owner
        response = await client.get(path)
        assert response.status_code == 200, (path, response.text)
        assert not [x for x in foreign if x in response.text], path

    # An ID of B inside the body, not the path.
    category = b.sql("SELECT id FROM menu_categories LIMIT 1")[0][0]
    body = {
        "category_id": str(category),
        "name_en": "X",
        "name_hi": "X",
        "price_paise": 100,
        "diet": "veg",
    }
    assert (await owner.post("/api/staff/menu/items", json=body)).status_code == 404
    line = {"menu_item_id": str(b.items["Dal makhani"]), "quantity": 1}
    assert (await diner.put("/api/diner/cart/lines", json=line)).status_code == 404
    response = await diner.put("/api/diner/cart/offer", json={"offer_id": offer})
    assert response.status_code == 404
    cart = b.sql("SELECT id, version FROM carts")[0]
    stolen = {"cart_id": str(cart[0]), "version": cart[1], "expected_total_paise": 25200}
    assert (await diner.post("/api/diner/orders", json=stolen)).status_code == 404
    ack = await owner.post("/api/staff/board/acknowledge", json={"order_ids": [theirs["id"]]})
    assert ack.json() == {"acknowledged": 0}


def snapshot(r: Restaurant) -> list[Any]:
    return [
        r.sql("SELECT id, name_en, in_stock, price_paise FROM menu_items ORDER BY id"),
        r.sql("SELECT id, label, code_version, active FROM dining_tables ORDER BY id"),
        r.sql("SELECT id, state, acknowledged_at FROM orders ORDER BY id"),
        r.sql("SELECT id, closed_at FROM table_sessions ORDER BY id"),
        r.sql("SELECT id, percent_bp, active FROM offers ORDER BY id"),
        r.sql("SELECT id, closed_at FROM tickets ORDER BY id"),
        r.sql("SELECT id, status FROM approvals ORDER BY id"),
        r.sql("SELECT id, status FROM bookings ORDER BY id"),
    ]


async def book(r: Restaurant) -> None:
    r.sql("UPDATE tenants SET bookings_enabled = true")
    evening = datetime.now(ZoneInfo("Asia/Kolkata")).replace(hour=20) + timedelta(days=2)
    body = {
        "starts_at": evening.isoformat(),
        "party_size": 2,
        "name": "Asha",
        "phone": "9999900001",
    }
    done = await r.browser().post(f"/api/public/{r.slug}/bookings", json=body)
    assert done.status_code == 201, done.text


async def test_X_TEN_02_a_query_without_the_tenant_filter_sees_only_its_own_tenant(
    make_restaurant: MakeRestaurant, settings: Settings
) -> None:
    a, b = await make_restaurant(), await make_restaurant()
    db = Database(settings)
    no_filter = select(func.count()).select_from(MenuItem)
    try:
        async with db.tenant_tx(a.tenant_id) as s:
            assert await s.scalar(no_filter) == len(a.items)
            stolen = select(MenuItem).where(MenuItem.tenant_id == b.tenant_id)
            assert (await s.scalars(stolen)).all() == []
            # Every table with tenant data, not only the menu.
            for table in Base.metadata.sorted_tables:
                if "tenant_id" in table.c and table.name != "tenant_directory":
                    foreign = (
                        select(func.count())
                        .select_from(table)
                        .where(table.c.tenant_id == b.tenant_id)
                    )
                    assert await s.scalar(foreign) == 0, table.name
        async with db.no_tenant_tx() as s:
            assert await s.scalar(no_filter) == 0, "no tenant set must mean no rows"
    finally:
        await db.close()


async def test_X_TEN_02_writing_into_another_tenant_is_refused_by_the_database(
    make_restaurant: MakeRestaurant, settings: Settings
) -> None:
    a, b = await make_restaurant(), await make_restaurant()
    url = settings.database_url.get_secret_value()
    async with await psycopg.AsyncConnection.connect(url) as conn:
        await conn.execute("SELECT set_config('app.tenant_id', %s, false)", (str(a.tenant_id),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            await conn.execute(
                "INSERT INTO dining_tables (tenant_id, label) VALUES (%s, 'x')", (b.tenant_id,)
            )
        await conn.rollback()
        await conn.execute("SELECT set_config('app.tenant_id', %s, false)", (str(a.tenant_id),))
        # Foreign key checks skip row-level security, so the key itself includes the tenant.
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            await conn.execute(
                "INSERT INTO table_sessions (tenant_id, table_id) VALUES (%s, %s)",
                (a.tenant_id, b.tables["1"]),
            )


@pytest.mark.parametrize("role", ["owner", "superuser", "bypassrls", "member_of_owner"])
async def test_X_TEN_03_refuses_to_start_with_an_unsafe_role(
    role: str, db_env: dict[str, str], settings: Settings
) -> None:
    admin = db_env["ADMIN_DATABASE_URL"]
    database = db_env["DATABASE_URL"].rsplit("/", 1)[1]
    if role == "owner":
        url = db_env["OWNER_DATABASE_URL"]
    elif role == "superuser":
        url = admin.rsplit("/", 1)[0] + "/" + database
    else:
        name = f"mehmaan_test_{role}"
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(f"DROP ROLE IF EXISTS {name}")
            conn.execute(f"CREATE ROLE {name} LOGIN PASSWORD 'x'")
            if role == "bypassrls":
                conn.execute(f"ALTER ROLE {name} BYPASSRLS")
            else:
                conn.execute(f"GRANT mehmaan_owner TO {name}")
        host = admin.split("@", 1)[1].rsplit("/", 1)[0]
        url = f"postgresql://{name}:x@{host}/{database}"
    try:
        db = Database(settings.model_copy(update={"database_url": SecretStr(url)}))
        with pytest.raises(UnsafeDatabaseRoleError):
            await db.assert_safe_role()
        await db.close()
    finally:
        if role in ("bypassrls", "member_of_owner"):
            with psycopg.connect(admin, autocommit=True) as conn:
                conn.execute(f"DROP ROLE {name}")


def test_X_TEN_03_the_server_itself_does_not_start(
    db_env: dict[str, str], settings: Settings
) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "app.server"],
        env={
            **os.environ,
            "DATABASE_URL": db_env["OWNER_DATABASE_URL"],
            "API_PORT": "0",
            "TABLE_TOKEN_KEY": "k" * 32,
            "WEB_ORIGIN": settings.web_origin,
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert "Refusing to start" in result.stdout


async def test_X_TEN_04_a_reused_connection_never_keeps_the_last_tenant(
    make_restaurant: MakeRestaurant, settings: Settings
) -> None:
    a, b = await make_restaurant(), await make_restaurant()
    one = Database(settings.model_copy(update={"db_pool_size": 1, "db_max_overflow": 0}))
    count = select(func.count()).select_from(MenuItem)
    pid = text("SELECT pg_backend_pid()")
    try:
        async with one.tenant_tx(a.tenant_id) as s:
            first = await s.scalar(pid)
            assert await s.scalar(count) == len(a.items)
        async with one.no_tenant_tx() as s:
            assert await s.scalar(pid) == first, "the test needs the same connection"
            assert await s.scalar(count) == 0
        # The same after a transaction that fails.
        with pytest.raises(ZeroDivisionError):
            async with one.tenant_tx(a.tenant_id) as s:
                _ = 1 / 0
        async with one.no_tenant_tx() as s:
            assert await s.scalar(count) == 0
        async with one.tenant_tx(b.tenant_id) as s:
            ids = set((await s.scalars(select(MenuItem.id))).all())
            assert ids == set(b.items.values())
    finally:
        await one.close()


async def test_X_TEN_04_many_tenants_at_once_over_a_tiny_pool(
    make_restaurant: MakeRestaurant, settings: Settings
) -> None:
    restaurants = [await make_restaurant() for _ in range(3)]
    async with serve(settings.model_copy(update={"db_pool_size": 2, "db_max_overflow": 0})) as url:
        clients: list[tuple[Restaurant, Browser]] = []
        for r in restaurants:
            r.base_url = url
            clients.append((r, await r.diner()))

        async def look(r: Restaurant, client: Browser) -> None:
            menu = (await client.get("/api/diner/menu")).json()
            assert {i["id"] for i in menu["items"]} == {str(i) for i in r.items.values()}

        await asyncio.gather(*(look(r, c) for _ in range(20) for r, c in clients))
