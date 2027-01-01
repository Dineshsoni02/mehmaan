"""What a diner's phone can call. Table and tenant come from the session, never from
the request, so there is no parameter to tamper with."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.deps import (
    DINER_COOKIE,
    DbDep,
    DinerTx,
    LimiterDep,
    SettingsDep,
    client_ip,
    find_diner,
)
from app.errors import AppError
from app.menu import MenuOut, load_diner_menu
from app.models import DinerSession, DiningTable, TableSession, Tenant
from app.security import CookieToken, TableToken

router = APIRouter(prefix="/api/diner", tags=["diner"])


class ScanIn(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class VisitOut(BaseModel):
    restaurant_en: str
    restaurant_hi: str
    table: str


def visit(tenant: Tenant, table: DiningTable) -> VisitOut:
    return VisitOut(
        restaurant_en=tenant.name_en,
        restaurant_hi=tenant.name_hi or tenant.name_en,
        table=table.label,
    )


@router.post("/session")
async def start_session(
    body: ScanIn,
    request: Request,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    limiter: LimiterDep,
) -> VisitOut:
    """Scan a table's code. Repeating it on the same phone keeps the same visit, so it
    needs no idempotency key."""
    limiter.check(f"scan:{client_ip(request)}", settings.rate_scan_ip_per_min)
    bad_code = AppError(
        403, "bad_table_code", "This table code no longer works. Ask staff for help."
    )
    token = TableToken.verify(body.token, settings.table_token_key.get_secret_value())
    if token is None:
        raise bad_code
    async with db.tenant_tx(token.tenant_id) as s:
        table = await s.scalar(
            select(DiningTable).where(
                DiningTable.tenant_id == token.tenant_id,
                DiningTable.id == token.table_id,
                DiningTable.active,
                DiningTable.code_version == token.code_version,
            )
        )
        tenant = await s.get(Tenant, token.tenant_id)
        if table is None or tenant is None:
            raise bad_code
        current = CookieToken.parse(request.cookies.get(DINER_COOKIE))
        if current and current.tenant_id == token.tenant_id:
            found = await find_diner(s, current)
            if found and found[2].id == table.id:
                return visit(tenant, table)

        # One open visit per table, by unique index. Two phones scanning at the same
        # moment join the same one.
        open_visit = select(TableSession).where(
            TableSession.tenant_id == tenant.id,
            TableSession.table_id == table.id,
            TableSession.closed_at.is_(None),
        )
        table_session = await s.scalar(open_visit)
        if table_session is None:
            await s.execute(
                pg_insert(TableSession)
                .values(tenant_id=tenant.id, table_id=table.id)
                .on_conflict_do_nothing()
            )
            table_session = (await s.scalars(open_visit)).one()
        cookie = CookieToken.new(tenant.id)
        lifetime = timedelta(hours=settings.diner_session_hours)
        s.add(
            DinerSession(
                tenant_id=tenant.id,
                table_session_id=table_session.id,
                token_hash=cookie.hash,
                code_version=table.code_version,
                expires_at=datetime.now(UTC) + lifetime,
            )
        )
        result = visit(tenant, table)
    response.set_cookie(
        DINER_COOKIE,
        cookie.value,
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return result


@router.get("/session")
async def current_session(tx: DinerTx) -> VisitOut:
    tenant = await tx.db.get_one(Tenant, tx.tenant_id)
    return visit(tenant, tx.table)


@router.get("/menu")
async def menu(tx: DinerTx) -> MenuOut:
    return await load_diner_menu(tx.db, tx.tenant_id)
