"""What guests are waiting for a person to do."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import or_, select

from app.deps import StaffTx
from app.errors import not_found
from app.events import emit
from app.models import DiningTable, TableSession, Ticket

router = APIRouter(prefix="/api/staff", tags=["requests"])
RECENT = timedelta(hours=2)


class TicketOut(BaseModel):
    id: uuid.UUID
    kind: str
    table: str
    message: str
    created_at: datetime
    closed_at: datetime | None


@router.get("/tickets")
async def tickets(tx: StaffTx) -> list[TicketOut]:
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
