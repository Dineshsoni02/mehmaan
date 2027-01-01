"""The order board, table visits and settings."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import STAFF_COOKIE, DbDep, SettingsDep, StaffTx, find_staff
from app.errors import AppError, not_found, unauthorized
from app.events import Hub, emit, last_seq
from app.models import Order, TableSession, Tenant
from app.order_states import ACTIVE, REASONS, Actor, State
from app.orders import OrderOut, describe, lock_order, move
from app.routes.staff import Strict, lock_table
from app.security import CookieToken

router = APIRouter(prefix="/api/staff", tags=["board"])

# Finished orders stay in sight for a while, so a mistake can be noticed.
RECENT = timedelta(hours=2)
RECENT_LIMIT = 20


class BoardOut(BaseModel):
    orders: list[OrderOut]
    cursor: int
    now: datetime


@router.get("/board")
async def board(tx: StaffTx) -> BoardOut:
    cursor = await last_seq(tx.db, tx.tenant_id)
    now = datetime.now(UTC)
    active = (
        await tx.db.scalars(
            select(Order)
            .where(Order.tenant_id == tx.tenant_id, Order.state.in_(ACTIVE))
            .order_by(Order.submitted_at)
        )
    ).all()
    recent = (
        await tx.db.scalars(
            select(Order)
            .where(
                Order.tenant_id == tx.tenant_id,
                Order.state.not_in(ACTIVE),
                Order.state_changed_at > now - RECENT,
            )
            .order_by(Order.state_changed_at.desc())
            .limit(RECENT_LIMIT)
        )
    ).all()
    return BoardOut(
        orders=await describe(tx.db, tx.tenant_id, [*active, *recent]), cursor=cursor, now=now
    )


def sse(content: object) -> StreamingResponse:
    return StreamingResponse(
        content,  # type: ignore[arg-type]
        media_type="text/event-stream",
        # no-transform keeps proxies, Next.js included, from holding it back to compress it.
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


Cursor = Annotated[int | None, Query(ge=0)]
LastEventId = Annotated[str | None, Header()]


def resume_from(after: int | None, last_event_id: str | None) -> int:
    """The browser's own reconnect sends Last-Event-ID, which is newer than the address."""
    if last_event_id and last_event_id.isascii() and last_event_id.isdigit():
        return int(last_event_id[:18])
    return after or 0


@router.get("/stream")
async def staff_stream(
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    after: Cursor = None,
    last_event_id: LastEventId = None,
) -> StreamingResponse:
    token = CookieToken.parse(request.cookies.get(STAFF_COOKIE))
    if token is None:
        raise unauthorized()

    async def allowed(s: AsyncSession) -> bool:
        return await find_staff(s, token) is not None

    async with db.tenant_tx(token.tenant_id) as s:
        if not await allowed(s):
            raise unauthorized()
    hub: Hub = request.app.state.hub
    hub.check_room(f"staff:{token.hash.hex()}")
    return sse(
        hub.stream(
            token.tenant_id,
            f"staff:{token.hash.hex()}",
            resume_from(after, last_event_id),
            still_allowed=allowed,
            table_session_id=None,
            beat_s=settings.stream_beat_s,
        )
    )


class MoveIn(Strict):
    to: State
    reason: str | None = Field(default=None, max_length=40)


class MoveOut(BaseModel):
    order: OrderOut
    # False when somebody else had already done it.
    changed: bool


@router.post("/orders/{order_id}/move")
async def move_order(order_id: uuid.UUID, body: MoveIn, tx: StaffTx) -> JSONResponse:
    order = await lock_order(tx.db, tx.tenant_id, order_id)
    if order is None:
        raise not_found("Order")
    reasons = REASONS.get(body.to)
    if (reasons is None) != (body.reason is None) or (reasons and body.reason not in reasons):
        raise AppError(422, "reason_needed", "Choose a reason.")
    before = order.state
    changed = await move(
        tx.db,
        order,
        body.to,
        actor=Actor.STAFF,
        actor_id=tx.user.id,
        reason=body.reason,
    )
    if changed:
        tx.audit(
            f"order.{body.to}", "order", order.id, number=order.number, before=before,
            reason=body.reason,
        )  # fmt: skip
    [out] = await describe(tx.db, tx.tenant_id, [order])
    return await tx.reply(MoveOut(order=out, changed=changed))


class AcknowledgeIn(Strict):
    order_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


@router.post("/board/acknowledge")
async def acknowledge(body: AcknowledgeIn, tx: StaffTx) -> JSONResponse:
    """Someone has seen these. Every tablet goes quiet for a minute; the orders still wait."""
    done = (
        await tx.db.scalars(
            update(Order)
            .where(
                Order.tenant_id == tx.tenant_id,
                Order.id.in_(body.order_ids),
                Order.state == State.AWAITING,
            )
            .values(acknowledged_at=datetime.now(UTC))
            .returning(Order.id)
        )
    ).all()
    if done:
        await emit(tx.db, tx.tenant_id, "acknowledged", table_session_id=None)
    return await tx.reply({"acknowledged": len(done)})


class TableStatus(BaseModel):
    table_id: uuid.UUID
    since: datetime
    rounds: int
    unfinished: int
    total_paise: int


@router.get("/visits")
async def visits(tx: StaffTx) -> list[TableStatus]:
    """Tables in use, with what they have ordered so far."""
    counts = and_(
        Order.tenant_id == TableSession.tenant_id, Order.table_session_id == TableSession.id
    )
    good = Order.state.not_in((State.REJECTED, State.CANCELLED))
    rows = await tx.db.execute(
        select(
            TableSession.table_id,
            TableSession.opened_at,
            func.count(Order.id).filter(good),
            func.count(Order.id).filter(Order.state.in_(ACTIVE)),
            func.coalesce(func.sum(Order.total_paise).filter(good), 0),
        )
        .outerjoin(Order, counts)
        .where(TableSession.tenant_id == tx.tenant_id, TableSession.closed_at.is_(None))
        .group_by(TableSession.id)
    )
    return [
        TableStatus(table_id=t, since=at, rounds=n, unfinished=open_, total_paise=int(total))
        for t, at, n, open_, total in rows
    ]


@router.post("/tables/{table_id}/clear")
async def clear_table(table_id: uuid.UUID, tx: StaffTx) -> JSONResponse:
    """The party has left. Their phones are signed out, and the next scan starts fresh."""
    table = await lock_table(tx, table_id)
    visit = await tx.db.scalar(
        select(TableSession)
        .where(
            TableSession.tenant_id == tx.tenant_id,
            TableSession.table_id == table.id,
            TableSession.closed_at.is_(None),
        )
        .with_for_update()
    )
    if visit is not None:
        busy = await tx.db.scalar(
            select(func.count())
            .select_from(Order)
            .where(
                Order.tenant_id == tx.tenant_id,
                Order.table_session_id == visit.id,
                Order.state.in_(ACTIVE),
            )
        )
        if busy:
            raise AppError(409, "table_busy", "This table still has unfinished orders.")
        visit.closed_at = datetime.now(UTC)
        tx.audit("table.cleared", "table", table.id)
        await emit(tx.db, tx.tenant_id, "visit_ended", table_session_id=visit.id)
    return await tx.reply({"cleared": visit is not None})


class SettingsBody(Strict):
    accept_timeout_s: int = Field(ge=60, le=3600, strict=True)
    flag_items: int = Field(ge=1, le=500, strict=True)
    flag_value_paise: int = Field(ge=100, le=100_000_000, strict=True)
    approval_timeout_s: int = Field(ge=60, le=3600, strict=True)
    goodwill_limit_paise: int = Field(ge=0, le=1_000_000, strict=True)
    high_value_paise: int = Field(ge=100, le=100_000_000, strict=True)


@router.get("/settings")
async def read_settings(tx: StaffTx) -> SettingsBody:
    tenant = await tx.db.get_one(Tenant, tx.tenant_id)
    # Not validated again: a value set by an operator outside the range must still show.
    return SettingsBody.model_construct(
        accept_timeout_s=tenant.accept_timeout_s,
        flag_items=tenant.flag_items,
        flag_value_paise=tenant.flag_value_paise,
        approval_timeout_s=tenant.approval_timeout_s,
        goodwill_limit_paise=tenant.goodwill_limit_paise,
        high_value_paise=tenant.high_value_paise,
    )


@router.put("/settings")
async def write_settings(body: SettingsBody, tx: StaffTx) -> JSONResponse:
    tx.require_owner()
    await tx.db.execute(update(Tenant).where(Tenant.id == tx.tenant_id).values(**body.model_dump()))
    tx.audit("settings.updated", "tenant", tx.tenant_id, **body.model_dump())
    return await tx.reply(body)
