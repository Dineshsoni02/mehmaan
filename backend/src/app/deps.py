"""Who is calling, and the transaction their request runs in.

`StaffTx` and `DinerTx` open the tenant transaction, check the session inside it,
and for changing requests claim the idempotency key. They use scope="function", so
the commit happens before the response is sent: nobody is told "done" about work
that then fails to commit.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from ipaddress import IPv4Network, IPv6Network, ip_address
from typing import Annotated, Any

from fastapi import Depends, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import Database
from app.errors import AppError, ReplayResponse, unauthorized
from app.limits import RateLimiter
from app.logs import tenant_id_var
from app.models import (
    AuditLog,
    DinerSession,
    DiningTable,
    IdempotencyKey,
    StaffSession,
    StaffUser,
    TableSession,
)
from app.security import CookieToken

STAFF_COOKIE = "mh_staff"
DINER_COOKIE = "mh_diner"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def get_db(request: Request) -> Database:
    db: Database = request.app.state.db
    return db


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_limiter(request: Request) -> RateLimiter:
    limiter: RateLimiter = request.app.state.limiter
    return limiter


DbDep = Annotated[Database, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_app_settings)]
LimiterDep = Annotated[RateLimiter, Depends(get_limiter)]


def client_ip(request: Request) -> str:
    """The address that rate limits count.

    Each proxy adds the address it heard from at the end of the header, and a client can
    put anything at the start. So read from the end, and only as far as our own proxies go.
    """
    settings = get_app_settings(request)
    address = request.client.host if request.client else "unknown"
    proxies = settings.proxies
    if not _is_ours(address, proxies):
        return address
    for value in reversed(",".join(request.headers.getlist(settings.client_ip_header)).split(",")):
        try:
            address = str(ip_address(value.strip()))
        except ValueError:
            break
        if not _is_ours(address, proxies):
            break
    return address


def _is_ours(address: str, proxies: tuple[IPv4Network | IPv6Network, ...]) -> bool:
    try:
        return any(ip_address(address) in network for network in proxies)
    except ValueError:
        return False


@dataclass(kw_only=True)
class Tx:
    db: AsyncSession
    tenant_id: uuid.UUID
    actor_type: str
    actor_id: uuid.UUID
    idempotency_key: str | None = None
    replied: bool = field(default=False, init=False)

    @property
    def actor(self) -> str:
        return f"{self.actor_type}:{self.actor_id}"

    def audit(
        self, action: str, subject_type: str, subject_id: uuid.UUID | None, **detail: Any
    ) -> None:
        self.db.add(
            AuditLog(
                tenant_id=self.tenant_id,
                actor_type=self.actor_type,
                actor_id=self.actor_id,
                action=action,
                subject_type=subject_type,
                subject_id=subject_id,
                detail=detail,
            )
        )

    async def claim(self, request: Request) -> None:
        """Take the idempotency key, or answer with what the first request returned.

        The insert waits if the same key is being used right now, so two copies of a
        request cannot both run. If the first one fails its key rolls back with it.
        """
        key = request.headers.get("idempotency-key", "")
        if not 8 <= len(key) <= 100:
            raise AppError(400, "idempotency_key_required", "Send an Idempotency-Key header.")
        digest = hashlib.sha256(
            f"{request.method} {request.url.path}\n".encode() + await request.body()
        ).digest()
        claimed = await self.db.execute(
            pg_insert(IdempotencyKey)
            .values(tenant_id=self.tenant_id, actor=self.actor, key=key, request_hash=digest)
            .on_conflict_do_nothing()
            .returning(IdempotencyKey.key)
        )
        self.idempotency_key = key
        if claimed.scalar_one_or_none():
            return
        stored = (
            await self.db.execute(
                select(IdempotencyKey).where(
                    IdempotencyKey.tenant_id == self.tenant_id,
                    IdempotencyKey.actor == self.actor,
                    IdempotencyKey.key == key,
                )
            )
        ).scalar_one()
        if stored.request_hash != digest:
            raise AppError(
                422, "idempotency_key_reused", "This key was used for a different request."
            )
        raise ReplayResponse(stored.status_code or 200, stored.response)

    async def reply(self, body: Any, status: int = 200) -> JSONResponse:
        """The response of a changing request, stored in the same transaction."""
        content = jsonable_encoder(body)
        await self.db.flush()
        await self.db.execute(
            update(IdempotencyKey)
            .where(
                IdempotencyKey.tenant_id == self.tenant_id,
                IdempotencyKey.actor == self.actor,
                IdempotencyKey.key == self.idempotency_key,
            )
            .values(status_code=status, response=content)
        )
        self.replied = True
        return JSONResponse(content, status_code=status)


@dataclass(kw_only=True)
class StaffCtx(Tx):
    user: StaffUser
    session: StaffSession

    def require_owner(self) -> None:
        if self.user.role != "owner":
            raise AppError(403, "owner_only", "Only the owner can do this.")


@dataclass(kw_only=True)
class DinerCtx(Tx):
    session: DinerSession
    table_session: TableSession
    table: DiningTable


async def find_staff(db: AsyncSession, token: CookieToken) -> tuple[StaffSession, StaffUser] | None:
    row = (
        await db.execute(
            select(StaffSession, StaffUser)
            .join(StaffUser, StaffUser.id == StaffSession.staff_user_id)
            .where(
                StaffSession.tenant_id == token.tenant_id,
                StaffSession.token_hash == token.hash,
                StaffSession.revoked_at.is_(None),
                StaffSession.expires_at > datetime.now(UTC),
                StaffUser.active,
            )
        )
    ).one_or_none()
    return (row[0], row[1]) if row else None


async def find_diner(
    db: AsyncSession, token: CookieToken
) -> tuple[DinerSession, TableSession, DiningTable] | None:
    """A diner session ends when it expires, staff clear the table, or the table's code
    is rotated."""
    row = (
        await db.execute(
            select(DinerSession, TableSession, DiningTable)
            .join(TableSession, TableSession.id == DinerSession.table_session_id)
            .join(DiningTable, DiningTable.id == TableSession.table_id)
            .where(
                DinerSession.tenant_id == token.tenant_id,
                DinerSession.token_hash == token.hash,
                DinerSession.expires_at > datetime.now(UTC),
                DinerSession.code_version == DiningTable.code_version,
                TableSession.closed_at.is_(None),
                DiningTable.active,
            )
        )
    ).one_or_none()
    return (row[0], row[1], row[2]) if row else None


async def staff_tx(
    request: Request, db: DbDep, settings: SettingsDep, limiter: LimiterDep
) -> AsyncIterator[StaffCtx]:
    token = CookieToken.parse(request.cookies.get(STAFF_COOKIE))
    if token is None:
        raise unauthorized()
    limiter.check(f"session:{token.hash.hex()}", settings.rate_session_per_min)
    async with db.tenant_tx(token.tenant_id) as session:
        found = await find_staff(session, token)
        if found is None:
            raise unauthorized()
        tenant_id_var.set(str(token.tenant_id))
        ctx = StaffCtx(
            db=session,
            tenant_id=token.tenant_id,
            actor_type="staff",
            actor_id=found[1].id,
            session=found[0],
            user=found[1],
        )
        if request.method not in SAFE_METHODS:
            await ctx.claim(request)
        yield ctx
        _check_replied(request, ctx)


async def diner_tx(
    request: Request, db: DbDep, settings: SettingsDep, limiter: LimiterDep
) -> AsyncIterator[DinerCtx]:
    token = CookieToken.parse(request.cookies.get(DINER_COOKIE))
    if token is None:
        raise unauthorized("scan_required", "Scan the code on your table.")
    limiter.check(f"session:{token.hash.hex()}", settings.rate_session_per_min)
    async with db.tenant_tx(token.tenant_id) as session:
        found = await find_diner(session, token)
        if found is None:
            raise unauthorized("session_ended", "This visit has ended. Scan the code again.")
        tenant_id_var.set(str(token.tenant_id))
        ctx = DinerCtx(
            db=session,
            tenant_id=token.tenant_id,
            actor_type="diner",
            actor_id=found[0].id,
            session=found[0],
            table_session=found[1],
            table=found[2],
        )
        if request.method not in SAFE_METHODS:
            await ctx.claim(request)
        yield ctx
        _check_replied(request, ctx)


def _check_replied(request: Request, ctx: Tx) -> None:
    if request.method not in SAFE_METHODS and not ctx.replied:
        raise RuntimeError(f"{request.url.path} must answer through tx.reply()")


StaffTx = Annotated[StaffCtx, Depends(staff_tx, scope="function")]
DinerTx = Annotated[DinerCtx, Depends(diner_tx, scope="function")]
