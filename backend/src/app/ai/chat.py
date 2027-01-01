"""The stored side of a chat: conversations, turns and the events the screen replays."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.events import CHANNEL
from app.models import ChatEvent, Conversation


def chat_key(conversation_id: uuid.UUID) -> str:
    return f"chat:{conversation_id}"


async def own_conversation(
    db: AsyncSession, tenant_id: uuid.UUID, diner_session_id: uuid.UUID, *, lock: bool = False
) -> Conversation | None:
    """The only way to a conversation: from the phone's own session, never by an ID."""
    query = select(Conversation).where(
        Conversation.tenant_id == tenant_id, Conversation.diner_session_id == diner_session_id
    )
    if lock:
        query = query.with_for_update()
    found: Conversation | None = await db.scalar(query)
    return found


async def start_conversation(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    diner_session_id: uuid.UUID,
    table_session_id: uuid.UUID,
) -> Conversation:
    await db.execute(
        pg_insert(Conversation)
        .values(
            tenant_id=tenant_id,
            diner_session_id=diner_session_id,
            table_session_id=table_session_id,
        )
        .on_conflict_do_nothing()
    )
    found = await own_conversation(db, tenant_id, diner_session_id, lock=True)
    if found is None:
        raise RuntimeError("conversation vanished")
    return found


async def add_event(
    db: AsyncSession, tenant_id: uuid.UUID, conversation_id: uuid.UUID, kind: str, **data: Any
) -> None:
    """Numbers are handed out under the conversation's row lock, so they have no gaps."""
    seq = (
        await db.execute(
            update(Conversation)
            .where(Conversation.tenant_id == tenant_id, Conversation.id == conversation_id)
            .values(event_seq=Conversation.event_seq + 1)
            .returning(Conversation.event_seq)
            .execution_options(synchronize_session=False)
        )
    ).scalar_one()
    await db.execute(
        insert(ChatEvent).values(
            tenant_id=tenant_id, conversation_id=conversation_id, seq=seq, kind=kind, data=data
        )
    )
    await db.execute(
        text("SELECT pg_notify(:channel, :key)"),
        {"channel": CHANNEL, "key": chat_key(conversation_id)},
    )
