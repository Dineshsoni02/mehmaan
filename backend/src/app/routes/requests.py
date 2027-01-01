"""What guests are waiting for a person to do."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from starlette.background import BackgroundTask

from app.approvals import decide, names
from app.deps import StaffCtx, StaffTx
from app.errors import not_found
from app.events import emit
from app.models import (
    Approval,
    Booking,
    ChatEvent,
    Conversation,
    DiningTable,
    Order,
    StaffUser,
    TableSession,
    Ticket,
)
from app.orders import OrderOut, describe
from app.routes.diner import kick
from app.routes.staff import Strict

router = APIRouter(prefix="/api/staff", tags=["requests"])
RECENT = timedelta(hours=2)


class TicketOut(BaseModel):
    id: uuid.UUID
    kind: str
    table: str
    message: str
    created_at: datetime
    closed_at: datetime | None


class Said(BaseModel):
    who: Literal["guest", "assistant"]
    text: str


class ApprovalOut(BaseModel):
    id: uuid.UUID
    action: str
    args_hash: str  # goes back with the answer: what was seen is what is decided
    status: str
    outcome: str | None
    table: str
    reason: str
    source: str
    created_at: datetime
    expires_at: datetime
    decided_by: str | None
    order: OrderOut | None
    dish_en: str | None
    dish_hi: str | None
    price_paise: int | None
    chat: list[Said]  # the last lines, if the assistant asked


class InboxOut(BaseModel):
    """What waits for a person, and what was dealt with lately."""

    approvals: list[ApprovalOut]
    tickets: list[TicketOut]
    bookings_waiting: int


@router.get("/inbox")
async def inbox(tx: StaffTx) -> InboxOut:
    waiting = await tx.db.scalar(
        select(func.count())
        .select_from(Booking)
        .where(
            Booking.tenant_id == tx.tenant_id,
            Booking.status == "requested",
            Booking.starts_at > datetime.now(UTC),
        )
    )
    return InboxOut(
        approvals=await _approvals(tx), tickets=await _tickets(tx), bookings_waiting=waiting or 0
    )


async def _approvals(tx: StaffCtx) -> list[ApprovalOut]:
    now = datetime.now(UTC)
    found = (
        await tx.db.execute(
            select(Approval, DiningTable.label, StaffUser.display_name)
            .join(TableSession, TableSession.id == Approval.table_session_id)
            .join(DiningTable, DiningTable.id == TableSession.table_id)
            .outerjoin(StaffUser, StaffUser.id == Approval.decided_by)
            .where(
                Approval.tenant_id == tx.tenant_id,
                or_(Approval.status == "pending", Approval.decided_at > now - RECENT),
            )
            .order_by(Approval.decided_at.desc().nulls_first(), Approval.created_at)
            .limit(50)
        )
    ).all()
    rows = [row[0] for row in found]
    about = await names(tx.db, tx.tenant_id, rows)
    orders = {
        o.id: o
        for o in await describe(
            tx.db,
            tx.tenant_id,
            list(
                await tx.db.scalars(
                    select(Order).where(
                        Order.tenant_id == tx.tenant_id,
                        Order.id.in_({r.order_id for r in rows if r.status == "pending"}),
                    )
                )
            ),
        )
    }
    return [
        ApprovalOut(
            id=r.id,
            action=r.action,
            args_hash=r.args_hash.hex(),
            status=r.status,
            outcome=r.outcome,
            table=label,
            reason=r.reason,
            source=r.source,
            created_at=r.created_at,
            expires_at=r.expires_at,
            decided_by=decider,
            order=orders.get(r.order_id) if r.order_id else None,
            dish_en=about[r.id]["dish_en"],
            dish_hi=about[r.id]["dish_hi"],
            price_paise=r.args.get("price_paise"),
            chat=await _last_words(tx, r) if r.status == "pending" else [],
        )
        for r, label, decider in found
    ]


async def _last_words(tx: StaffCtx, row: Approval) -> list[Said]:
    if row.source != "assistant":
        return []
    events = await tx.db.scalars(
        select(ChatEvent)
        .join(Conversation, Conversation.id == ChatEvent.conversation_id)
        .where(
            ChatEvent.tenant_id == tx.tenant_id,
            Conversation.diner_session_id == row.diner_session_id,
            ChatEvent.kind.in_(("guest", "text")),
            ChatEvent.at <= row.created_at,
        )
        .order_by(ChatEvent.seq.desc())
        .limit(6)
    )
    return [
        Said(who="guest" if e.kind == "guest" else "assistant", text=e.data["text"])
        for e in reversed(events.all())
    ]


class DecisionIn(Strict):
    approve: bool
    args_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


@router.post("/approvals/{approval_id}/decide")
async def decide_approval(
    approval_id: uuid.UUID, body: DecisionIn, tx: StaffTx, request: Request
) -> JSONResponse:
    row = await decide(
        tx.db,
        tx.tenant_id,
        approval_id,
        approve=body.approve,
        args_hash=bytes.fromhex(body.args_hash),
        staff_user_id=tx.user.id,
    )
    response = await tx.reply({"status": row.status})
    response.background = BackgroundTask(kick, request.app.state.runner, tx.tenant_id, row.id)
    return response


async def _tickets(tx: StaffCtx) -> list[TicketOut]:
    """Open ones first, longest waiting on top; then those dealt with lately."""
    rows = await tx.db.execute(
        select(Ticket, DiningTable.label)
        .join(TableSession, TableSession.id == Ticket.table_session_id)
        .join(DiningTable, DiningTable.id == TableSession.table_id)
        .where(
            Ticket.tenant_id == tx.tenant_id,
            or_(Ticket.closed_at.is_(None), Ticket.closed_at > datetime.now(UTC) - RECENT),
        )
        .order_by(Ticket.closed_at.desc().nulls_first(), Ticket.created_at)
        .limit(100)
    )
    return [ticket_out(t, label) for t, label in rows]


def ticket_out(ticket: Ticket, table: str) -> TicketOut:
    return TicketOut(
        id=ticket.id,
        kind=ticket.kind,
        table=table,
        message=ticket.message,
        created_at=ticket.created_at,
        closed_at=ticket.closed_at,
    )


@router.post("/tickets/{ticket_id}/close")
async def close_ticket(ticket_id: uuid.UUID, tx: StaffTx) -> JSONResponse:
    ticket = await tx.db.scalar(
        select(Ticket)
        .where(Ticket.tenant_id == tx.tenant_id, Ticket.id == ticket_id)
        .with_for_update()
    )
    if ticket is None:
        raise not_found("Request")
    if ticket.closed_at is None:
        ticket.closed_at, ticket.closed_by = datetime.now(UTC), tx.user.id
        tx.audit("ticket.closed", "ticket", ticket.id, kind=ticket.kind)
        await emit(tx.db, tx.tenant_id, "request", table_session_id=ticket.table_session_id)
    return await tx.reply({"closed": True})
