"""A throwaway restaurant with clients that behave like the browser does."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

import httpx
from sqlalchemy import Connection, Engine, insert, select, text

from app.config import Settings
from app.models import MenuItem, Offer, StaffUser, Tenant
from app.security import TableToken, hash_password
from app.seed import create_tenant, seed_menu, seed_policies, seed_tables, set_tenant

ORIGIN = "http://testserver.local"
PASSWORD = "correct horse battery"


@lru_cache
def _password_hash() -> str:
    return hash_password(PASSWORD)  # slow on purpose, so once per run


class Browser(httpx.AsyncClient):
    """Sends what the web app sends: Origin, our header, and a fresh idempotency key."""

    async def request(  # type: ignore[override]
        self, method: str, url: str, *, key: str | None = None, **kwargs: Any
    ) -> httpx.Response:
        headers = {"Origin": ORIGIN, "X-Requested-With": "mehmaan"}
        if method not in ("GET", "HEAD"):
            headers["Idempotency-Key"] = key or uuid.uuid4().hex
        headers.update(kwargs.pop("headers", None) or {})
        return await super().request(method, url, headers=headers, **kwargs)

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:  # type: ignore[override]
        return await self.request("POST", url, **kwargs)

    async def put(self, url: str, **kwargs: Any) -> httpx.Response:  # type: ignore[override]
        return await self.request("PUT", url, **kwargs)


@dataclass
class Restaurant:
    engine: Engine
    base_url: str
    settings: Settings
    tenant_id: uuid.UUID
    slug: str
    tables: dict[str, uuid.UUID]
    items: dict[str, uuid.UUID]
    clients: list[Browser] = field(default_factory=list)

    @classmethod
    def create(cls, engine: Engine, base_url: str, settings: Settings) -> Restaurant:
        slug = f"t-{uuid.uuid4().hex[:12]}"
        with engine.begin() as conn:
            tenant_id = create_tenant(conn, slug, name_en=f"Kitchen {slug}")
            seed_menu(conn, tenant_id)
            tables = seed_tables(conn, tenant_id)
            seed_policies(conn, tenant_id)
            conn.execute(
                insert(StaffUser),
                [
                    {
                        "tenant_id": tenant_id,
                        "username": name,
                        "display_name": name.title(),
                        "role": role,
                        "password_hash": _password_hash(),
                    }
                    for name, role in (("owner", "owner"), ("staff", "staff"), ("staff2", "staff"))
                ],
            )
            items = {
                name: item_id
                for item_id, name in conn.execute(select(MenuItem.id, MenuItem.name_en))
            }
        return cls(engine, base_url, settings, tenant_id, slug, tables, items)

    async def close(self) -> None:
        for client in self.clients:
            await client.aclose()
        # In a thread: this waits for locks that the server may hold, and the server runs on
        # the same event loop.
        await asyncio.to_thread(self._delete)

    def _delete(self) -> None:
        with self.engine.begin() as conn:
            set_tenant(conn, self.tenant_id)
            conn.execute(Tenant.__table__.delete().where(Tenant.id == self.tenant_id))  # type: ignore[attr-defined]

    def sql(self, statement: str, **params: Any) -> list[Any]:
        """Direct access as the table owner, to arrange or inspect state."""

        def run(conn: Connection) -> list[Any]:
            result = conn.execute(text(statement), params)
            return list(result.all()) if result.returns_rows else []

        with self.engine.begin() as conn:
            set_tenant(conn, self.tenant_id)
            # Waiting for a row that the app holds would stop the app as well: fail instead.
            conn.execute(text("SET LOCAL lock_timeout = '10s'"))
            return run(conn)

    async def change(self, statement: str, **params: Any) -> list[Any]:
        """For rows that the app may hold at this moment. In a thread, because the app runs on
        the same event loop: waiting for it here would stop it, and both would wait for ever."""
        return await asyncio.to_thread(self.sql, statement, **params)

    def browser(self) -> Browser:
        # The server closes an idle connection after 5 seconds. Let go of it before that, or a
        # request may be sent into a connection that is just being closed.
        limits = httpx.Limits(keepalive_expiry=2)
        client = Browser(base_url=self.base_url, timeout=20, limits=limits)
        self.clients.append(client)
        return client

    def token(self, label: str, *, version: int = 1, expires_at: int = 0) -> str:
        token = TableToken(self.tenant_id, self.tables[label], version, expires_at)
        return token.sign(self.settings.table_token_key.get_secret_value())

    async def staff(self, username: str = "staff") -> Browser:
        client = self.browser()
        response = await client.post(
            "/api/staff/login",
            json={"restaurant": self.slug, "username": username, "password": PASSWORD},
        )
        assert response.status_code == 200, response.text
        return client

    async def diner(self, label: str = "4") -> Browser:
        client = self.browser()
        response = await client.post("/api/diner/session", json={"token": self.token(label)})
        assert response.status_code == 200, response.text
        return client


def make_offer(r: Restaurant, **values: Any) -> str:
    """An offer that runs now, unless `values` say otherwise. Returns its ID."""
    now = datetime.now(UTC)
    row = {
        "tenant_id": r.tenant_id,
        "name_en": "House offer",
        "name_hi": "हमारा ऑफ़र",
        "starts_at": now - timedelta(hours=1),
        "ends_at": now + timedelta(hours=1),
        **values,
    }
    with r.engine.begin() as conn:
        set_tenant(conn, r.tenant_id)
        return str(conn.execute(insert(Offer).values(**row).returning(Offer.id)).scalar_one())


async def fill(
    diner: Browser, rest: Restaurant, dishes: dict[str, int], *, options: list[str] | None = None
) -> dict[str, Any]:
    """Put dishes in the cart and return it. Required options take the first choice."""
    menu = {i["id"]: i for i in (await diner.get("/api/diner/menu")).json()["items"]}
    cart: dict[str, Any] = {}
    for name, quantity in dishes.items():
        item = menu[str(rest.items[name])]
        chosen = [
            o["id"]
            for g in item["option_groups"]
            for k, o in enumerate(g["options"])
            if (options and o["name_en"] in options)
            or (not options and k == 0 and g["min_select"] > 0)
        ]
        response = await diner.put(
            "/api/diner/cart/lines",
            json={"menu_item_id": item["id"], "option_ids": chosen, "quantity": quantity},
        )
        assert response.status_code == 200, response.text
        cart = response.json()
    return cart


async def send(diner: Browser, cart: dict[str, Any], **changes: Any) -> httpx.Response:
    return await diner.post(
        "/api/diner/orders",
        json={
            "cart_id": cart["id"],
            "version": cart["version"],
            "expected_total_paise": cart["totals"]["total_paise"],
            **changes,
        },
    )


async def order(diner: Browser, rest: Restaurant, dishes: dict[str, int]) -> dict[str, Any]:
    response = await send(diner, await fill(diner, rest, dishes))
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


async def move(staff: Browser, order_id: str, to: str, reason: str | None = None) -> httpx.Response:
    return await staff.post(f"/api/staff/orders/{order_id}/move", json={"to": to, "reason": reason})
