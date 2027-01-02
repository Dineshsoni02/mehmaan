"""The start page of the local demo: table links, a code to scan and the demo sign-in.

Everything here is public on purpose. `create_app` adds these routes only if DEMO_MODE is on,
and the settings refuse DEMO_MODE on a public address.
"""

from __future__ import annotations

import io
from typing import Annotated, Literal
from urllib.parse import urlsplit

import segno
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import Database
from app.deps import DbDep, SettingsDep
from app.errors import not_found
from app.models import DiningTable, Tenant, TenantDirectory
from app.security import TableToken

router = APIRouter(prefix="/api/demo", tags=["demo"])


class DemoTable(BaseModel):
    label: str
    path: str


class DemoAccount(BaseModel):
    role: Literal["owner", "staff"]
    username: str
    password: str


class DemoOut(BaseModel):
    slug: str
    restaurant_en: str
    restaurant_hi: str
    address: str
    phones: bool  # can another device open `address`?
    bookings: bool
    assistant: bool
    tables: list[DemoTable]
    accounts: list[DemoAccount]


async def _restaurant(db: Database, settings: Settings) -> Tenant:
    async with db.no_tenant_tx() as s:
        tenant_id = await s.scalar(
            select(TenantDirectory.tenant_id).where(
                TenantDirectory.slug == settings.demo_restaurant
            )
        )
    if tenant_id is None:
        raise not_found("Page")
    async with db.tenant_tx(tenant_id) as s:
        return (await s.scalars(select(Tenant).where(Tenant.id == tenant_id))).one()


async def _tables(s: AsyncSession, tenant: Tenant) -> list[DiningTable]:
    rows = await s.scalars(
        select(DiningTable)
        .where(DiningTable.tenant_id == tenant.id, DiningTable.active)
        .order_by(func.length(DiningTable.label), DiningTable.label)
    )
    return list(rows)


def _path(table: DiningTable, settings: Settings) -> str:
    token = TableToken(table.tenant_id, table.id, table.code_version)
    return f"/t/{token.sign(settings.table_token_key.get_secret_value())}"


@router.get("")
async def demo(db: DbDep, settings: SettingsDep) -> DemoOut:
    tenant = await _restaurant(db, settings)
    async with db.tenant_tx(tenant.id) as s:
        tables = [
            DemoTable(label=t.label, path=_path(t, settings)) for t in await _tables(s, tenant)
        ]
    secrets: tuple[tuple[Literal["owner", "staff"], SecretStr | None], ...] = (
        ("owner", settings.seed_owner_password),
        ("staff", settings.seed_staff_password),
    )
    return DemoOut(
        slug=settings.demo_restaurant,
        restaurant_en=tenant.name_en,
        restaurant_hi=tenant.name_hi,
        address=settings.web_origin,
        phones=urlsplit(settings.web_origin).hostname not in ("localhost", "127.0.0.1"),
        bookings=tenant.bookings_enabled,
        assistant=settings.ai_enabled and settings.anthropic_api_key is not None,
        tables=tables,
        accounts=[
            DemoAccount(role=role, username=role, password=secret.get_secret_value())
            for role, secret in secrets
            if secret
        ],
    )


@router.get("/qr.svg")
async def demo_code(
    db: DbDep, settings: SettingsDep, table: Annotated[str, Query(max_length=20)]
) -> Response:
    tenant = await _restaurant(db, settings)
    async with db.tenant_tx(tenant.id) as s:
        found = next((t for t in await _tables(s, tenant) if t.label == table), None)
    if found is None:
        raise not_found("Table")
    out = io.BytesIO()
    segno.make(f"{settings.web_origin}{_path(found, settings)}", error="m", micro=False).save(
        out, kind="svg", scale=8, border=3, dark="#000", light="#fff", xmldecl=False
    )
    return Response(out.getvalue(), media_type="image/svg+xml")
