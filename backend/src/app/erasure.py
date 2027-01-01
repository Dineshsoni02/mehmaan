"""Deleting everything that is known about a guest, and being able to do it again.

What stays are orders, as business records: dishes, amounts, times and a table, with no name,
number or chat, and no link to a guest. See docs/PRIVACY.md.

A backup from before still holds what was deleted here. Each deletion therefore writes one
log line with the random IDs it covered, and `app.cli erase-again` repeats them after a
restore.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.memory import forget
from app.models import (
    Approval,
    Booking,
    Conversation,
    Customer,
    DinerSession,
    IdempotencyKey,
    Ticket,
)

log = logging.getLogger("app.erasure")


@dataclass(frozen=True)
class Who:
    """Random IDs only, so this may be logged."""

    customers: list[uuid.UUID] = field(default_factory=list)
    sessions: list[uuid.UUID] = field(default_factory=list)
    bookings: list[uuid.UUID] = field(default_factory=list)


async def with_number(db: AsyncSession, tenant_id: uuid.UUID, phone_hash: bytes) -> Who:
    """Everything that was ever left under one phone number."""
    customers = await db.scalars(
        select(Customer.id).where(
            Customer.tenant_id == tenant_id, Customer.phone_hash == phone_hash
        )
    )
    bookings = await db.scalars(
        select(Booking.id).where(Booking.tenant_id == tenant_id, Booking.phone_hash == phone_hash)
    )
    return Who(customers=list(customers), bookings=list(bookings))


async def erase(
    db: AsyncSession, tenant_id: uuid.UUID, who: Who, *, keep_key: str | None = None
) -> None:
    """`keep_key`: the idempotency key of the request that asks for this."""
    # Locked, so that a scan in this moment cannot add a visit behind our back.
    customers = list(
        await db.scalars(
            select(Customer.id)
            .where(Customer.tenant_id == tenant_id, Customer.id.in_(who.customers))
            .with_for_update()
        )
    )
    sessions = list(
        await db.scalars(
            select(DinerSession.id).where(
                DinerSession.tenant_id == tenant_id,
                or_(DinerSession.customer_id.in_(customers), DinerSession.id.in_(who.sessions)),
            )
        )
    )
    await _approvals(db, tenant_id, sessions)
    chats = (
        await db.scalars(
            select(Conversation)
            .where(Conversation.tenant_id == tenant_id, Conversation.diner_session_id.in_(sessions))
            .order_by(Conversation.id)
            .with_for_update()
        )
    ).all()
    await forget(db, [c.thread_id for c in chats])
    for chat in chats:
        await db.delete(chat)  # with its messages, events and steps
    await db.execute(
        update(Ticket)
        .where(Ticket.tenant_id == tenant_id, Ticket.diner_session_id.in_(sessions))
        .values(message="")
    )
    await db.execute(
        delete(IdempotencyKey).where(
            IdempotencyKey.tenant_id == tenant_id,
            IdempotencyKey.actor.in_([f"diner:{i}" for i in sessions]),
            IdempotencyKey.key != (keep_key or ""),
        )
    )
    await db.execute(
        delete(Booking).where(Booking.tenant_id == tenant_id, Booking.id.in_(who.bookings))
    )
    # Consents go with it, and its visits lose the link to it.
    await db.execute(
        delete(Customer).where(Customer.tenant_id == tenant_id, Customer.id.in_(customers))
    )
    await db.flush()
    log.info(
        "erased",
        extra={
            "erased": {
                "tenant": str(tenant_id),
                "customers": [str(i) for i in who.customers],
                "sessions": [str(i) for i in sessions],
                "bookings": [str(i) for i in who.bookings],
            }
        },
    )


async def _approvals(db: AsyncSession, tenant_id: uuid.UUID, sessions: Sequence[uuid.UUID]) -> None:
    """The guest's words go. A question nobody has answered is closed. One that staff have
    just approved is carried out, and the worker deletes its thread a day later: it holds
    nothing but the ID of an order or a dish."""
    now = datetime.now(UTC)
    rows = (
        await db.scalars(
            select(Approval)
            .where(Approval.tenant_id == tenant_id, Approval.diner_session_id.in_(sessions))
            .order_by(Approval.id)
            .with_for_update()
        )
    ).all()
    over = [r for r in rows if r.finished_at or r.status == "pending"]
    # First the threads: once no row names them, the database hides them from us.
    await forget(db, [r.thread_id for r in over if r.thread_id])
    for row in rows:
        row.reason = ""
        if row.status == "pending":
            row.status, row.decided_at, row.finished_at = "expired", now, now
    for row in over:
        row.thread_id = None
