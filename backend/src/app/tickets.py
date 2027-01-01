"""Asking for a person. Works with and without the assistant."""

from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.events import emit
from app.models import Ticket

Kind = Literal["person", "complaint", "refund"]
MAX_MESSAGE = 300


async def open_ticket(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    table_session_id: uuid.UUID,
    diner_session_id: uuid.UUID,
    kind: Kind,
    message: str = "",
) -> bool:
    """False if this phone already has one like it open: staff know, and need no second bell."""
    made = await db.scalar(
        pg_insert(Ticket)
        .values(
            tenant_id=tenant_id,
            table_session_id=table_session_id,
            diner_session_id=diner_session_id,
            kind=kind,
            message=message.strip()[:MAX_MESSAGE],
        )
        .on_conflict_do_nothing()
        .returning(Ticket.id)
    )
    if made:
        await emit(db, tenant_id, "request", table_session_id=table_session_id)
    return made is not None
