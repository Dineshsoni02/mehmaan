"""The start page of the local demo: table links, a code to scan and the demo sign-in.

Everything here is public on purpose. `create_app` adds these routes only if DEMO_MODE is on,
and the settings refuse DEMO_MODE on a public address.
"""

from __future__ import annotations

import io
import logging
import os
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import segno
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.guard import Guard
from app.ai.model import check_key, connect, with_key
from app.config import Settings
from app.db import Database
from app.deps import DbDep, SettingsDep
from app.errors import AppError, not_found
from app.models import DiningTable, Tenant, TenantDirectory
from app.private import Vault
from app.security import TableToken

log = logging.getLogger("app.demo")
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
    assistant: str | None  # the model that answers guests
    own_key: bool  # it came from the start page, so it can be removed there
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
async def demo(db: DbDep, settings: SettingsDep, request: Request) -> DemoOut:
    tenant = await _restaurant(db, settings)
    async with db.tenant_tx(tenant.id) as s:
        tables = [
            DemoTable(label=t.label, path=_path(t, settings)) for t in await _tables(s, tenant)
        ]
    secrets: tuple[tuple[Literal["owner", "staff"], SecretStr | None], ...] = (
        ("owner", settings.seed_owner_password),
        ("staff", settings.seed_staff_password),
    )
    guard: Guard = request.app.state.guard
    return DemoOut(
        slug=settings.demo_restaurant,
        restaurant_en=tenant.name_en,
        restaurant_hi=tenant.name_hi,
        address=settings.web_origin,
        phones=urlsplit(settings.web_origin).hostname not in ("localhost", "127.0.0.1"),
        bookings=tenant.bookings_enabled,
        assistant=guard.brain.model_for("agent") if guard.configured and guard.brain else None,
        own_key=bool(getattr(request.app.state, "own_key", False)) or _has_file(settings),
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


# --- The assistant's API key ------------------------------------------------


class KeyIn(BaseModel):
    key: SecretStr = Field(min_length=20, max_length=300)


def _has_file(settings: Settings) -> bool:
    return bool(settings.demo_key_file) and Path(settings.demo_key_file).is_file()


def saved_key(settings: Settings) -> Settings | None:
    """The settings with the key from the start page, if one was saved."""
    if not settings.demo_mode or not _has_file(settings):
        return None
    try:
        vault = Vault(settings.data_key.get_secret_value())
        return with_key(settings, vault.open(Path(settings.demo_key_file).read_bytes()))
    except (InvalidToken, OSError):
        log.warning("the saved API key cannot be read; enter it again")
        return None


def _save(settings: Settings, key: str | None) -> None:
    if not settings.demo_key_file:
        return
    path = Path(settings.demo_key_file)
    path.unlink(missing_ok=True)
    if key:
        # Created readable for this user only, not changed to that afterwards.
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(Vault(settings.data_key.get_secret_value()).seal(key))


def _only_on_this_computer(request: Request) -> None:
    """Over the Wi-Fi the page is plain http, where a key could be read on its way. This
    stops an honest mistake, not an attacker: such a person only ever harms the demo."""
    host = urlsplit(request.headers.get("origin", "")).hostname
    if host not in ("localhost", "127.0.0.1"):
        raise AppError(403, "only_this_computer", "Open the start page on the computer itself.")


@router.put("/key", status_code=204)
async def set_key(body: KeyIn, request: Request, settings: SettingsDep) -> None:
    _only_on_this_computer(request)
    key = body.key.get_secret_value().strip()
    if not key.isascii() or not key.isprintable() or " " in key:
        raise AppError(422, "key_refused", "This is not an API key.")
    chosen = with_key(settings, key)
    if problem := await check_key(chosen):
        raise AppError(422, problem, "The key does not work.")
    _save(settings, key)
    request.app.state.guard.brain = connect(chosen)
    request.app.state.own_key = True


@router.delete("/key", status_code=204)
async def forget_key(request: Request, settings: SettingsDep) -> None:
    _only_on_this_computer(request)
    _save(settings, None)
    request.app.state.guard.brain = connect(settings)
    request.app.state.own_key = False
