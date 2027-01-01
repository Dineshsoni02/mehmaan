"""What a diner's phone can call. Table and tenant come from the session, never from
the request, so there is no parameter to tamper with."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from app.ai.runner import Runner
from app.approvals import ask_to_cancel
from app.deps import (
    DINER_COOKIE,
    DbDep,
    DinerCtx,
    DinerTx,
    LimiterDep,
    SettingsDep,
    client_ip,
    find_diner,
)
from app.errors import AppError, unauthorized
from app.events import Hub, last_seq
from app.menu import MenuOut, load_diner_menu
from app.models import Approval, Customer, DinerSession, DiningTable, Order, TableSession, Tenant
from app.order_states import State
from app.orders import (
    MAX_QUANTITY,
    CancelRequest,
    CartOut,
    DinerOrderOut,
    cancel_by_diner,
    describe,
    lock_order,
    read_cart,
    set_line,
    submit_cart,
)
from app.routes.board import Cursor, LastEventId, resume_from, sse
from app.routes.guest import guest_cookie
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
        known = CookieToken.parse(request.cookies.get(guest_cookie(tenant.id)))
        guest_id = None
        if known and known.tenant_id == tenant.id:
            # A guest who asked to be remembered on this phone.
            guest_id = await s.scalar(
                update(Customer)
                .where(Customer.tenant_id == tenant.id, Customer.token_hash == known.hash)
                .values(last_seen_at=datetime.now(UTC))
                .returning(Customer.id)
            )
        cookie = CookieToken.new(tenant.id)
        lifetime = timedelta(hours=settings.diner_session_hours)
        s.add(
            DinerSession(
                tenant_id=tenant.id,
                table_session_id=table_session.id,
                customer_id=guest_id,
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


# --- Cart and orders -------------------------------------------------------


class CartLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    menu_item_id: uuid.UUID
    option_ids: list[uuid.UUID] = Field(default=[], max_length=20)
    quantity: int = Field(ge=0, le=MAX_QUANTITY, strict=True)


@router.get("/cart")
async def get_cart(tx: DinerTx) -> CartOut:
    return await read_cart(tx.db, tx.tenant_id, tx.session.id)


@router.put("/cart/lines")
async def put_line(body: CartLineIn, tx: DinerTx) -> JSONResponse:
    return await tx.reply(await set_line(tx.db, tx.tenant_id, tx.session.id, **body.model_dump()))


class SubmitIn(BaseModel):
    """What the diner saw and agreed to. If it no longer matches, nothing is ordered."""

    model_config = ConfigDict(extra="forbid")

    cart_id: uuid.UUID
    version: int = Field(ge=1, strict=True)
    expected_total_paise: int = Field(ge=0, strict=True)


async def _describe(tx: DinerCtx, orders: list[Order]) -> list[DinerOrderOut]:
    mine = {o.id for o in orders if o.diner_session_id == tx.session.id}
    asked = {
        a.order_id: CancelRequest(status=a.status, outcome=a.outcome)
        for a in await tx.db.scalars(
            select(Approval)
            .where(Approval.tenant_id == tx.tenant_id, Approval.order_id.in_(mine))
            .order_by(Approval.created_at)  # the latest one stays
        )
    }
    return [
        DinerOrderOut(
            **o.model_dump(exclude={"flags"}),
            flags=[],  # meant for staff
            gift="gift" in o.flags,
            mine=o.id in mine,
            cancel_request=asked.get(o.id),
        )
        for o in await describe(tx.db, tx.tenant_id, orders)
    ]


@router.post("/orders", status_code=201)
async def submit(body: SubmitIn, tx: DinerTx) -> JSONResponse:
    order = await submit_cart(
        tx.db, tx.tenant_id, tx.session.id, tx.table_session.id, **body.model_dump()
    )
    [out] = await _describe(tx, [order])
    return await tx.reply(out, 201)


class OrdersOut(BaseModel):
    """Everything this table has ordered during the visit, newest round first."""

    orders: list[DinerOrderOut]
    table_total_paise: int
    cursor: int
    now: datetime


@router.get("/orders")
async def list_orders(tx: DinerTx) -> OrdersOut:
    cursor = await last_seq(tx.db, tx.tenant_id)
    orders = (
        await tx.db.scalars(
            select(Order)
            .where(Order.tenant_id == tx.tenant_id, Order.table_session_id == tx.table_session.id)
            .order_by(Order.round.desc())
            .limit(50)
        )
    ).all()
    closed = (State.REJECTED, State.CANCELLED)
    return OrdersOut(
        orders=await _describe(tx, list(orders)),
        table_total_paise=sum(o.total_paise for o in orders if o.state not in closed),
        cursor=cursor,
        now=datetime.now(UTC),
    )


@router.post("/orders/{order_id}/cancel")
async def cancel(order_id: uuid.UUID, tx: DinerTx, request: Request) -> JSONResponse:
    """Before staff accept, this cancels (200). After that it asks them (202)."""
    who = (tx.db, tx.tenant_id)
    order = await lock_order(*who, order_id)
    if order is None or order.state not in (State.ACCEPTED, State.PREPARING):
        order = await cancel_by_diner(*who, tx.session.id, tx.table_session.id, order_id)
        [out] = await _describe(tx, [order])
        return await tx.reply(out)
    asked = await ask_to_cancel(
        *who,
        diner_session_id=tx.session.id,
        table_session_id=tx.table_session.id,
        order_id=order_id,
        source="tap",
    )
    [out] = await _describe(tx, [order])
    response = await tx.reply(out, 202)
    response.background = BackgroundTask(kick, request.app.state.runner, tx.tenant_id, asked.id)
    return response


async def kick(runner: Runner, tenant_id: uuid.UUID, approval_id: uuid.UUID) -> None:
    """As a background task this runs after the response, and so after the commit."""
    runner.kick_approval(tenant_id, approval_id)


@router.get("/stream")
async def diner_stream(
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    after: Cursor = None,
    last_event_id: LastEventId = None,
) -> StreamingResponse:
    token = CookieToken.parse(request.cookies.get(DINER_COOKIE))
    if token is None:
        raise unauthorized("scan_required", "Scan the code on your table.")

    async def allowed(s: AsyncSession) -> bool:
        return await find_diner(s, token) is not None

    async with db.tenant_tx(token.tenant_id) as s:
        found = await find_diner(s, token)
        if found is None:
            raise unauthorized("session_ended", "This visit has ended. Scan the code again.")
        table_session_id = found[1].id
    hub: Hub = request.app.state.hub
    hub.check_room(f"diner:{token.hash.hex()}")
    return sse(
        hub.stream(
            token.tenant_id,
            f"diner:{token.hash.hex()}",
            resume_from(after, last_event_id),
            still_allowed=allowed,
            table_session_id=table_session_id,
            beat_s=settings.stream_beat_s,
        )
    )
