"""Reports, and what the assistant did in each chat. Owner only: chats may be personal."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.approvals import names
from app.deps import SettingsDep, StaffTx
from app.errors import not_found
from app.models import (
    Approval,
    ChatEvent,
    ChatTurn,
    Conversation,
    DiningTable,
    TableSession,
    Tenant,
    Ticket,
)
from app.reports import Report, report

router = APIRouter(prefix="/api/staff", tags=["reports"])


@router.get("/reports")
async def read_report(
    tx: StaffTx, settings: SettingsDep, days: Annotated[int, Query(ge=1, le=92)] = 7
) -> Report:
    tx.require_owner()
    tenant = await tx.db.get_one(Tenant, tx.tenant_id)
    return await report(
        tx.db, tx.tenant_id, tenant.timezone, days, settings.retain_chat_days, datetime.now(UTC)
    )


class ChatOut(BaseModel):
    id: uuid.UUID
    table: str
    started_at: datetime
    turns: int
    failed: int
    handed_over: bool
    cost_nano_usd: int
    first_message: str


class ChatsOut(BaseModel):
    timezone: str
    chats: list[ChatOut]


@router.get("/chats")
async def list_chats(tx: StaffTx, before: datetime | None = None) -> ChatsOut:
    tx.require_owner()
    turn = ChatTurn.conversation_id == Conversation.id
    opening = aliased(ChatTurn)
    ticket = (
        select(Ticket.id)
        .where(
            Ticket.tenant_id == Conversation.tenant_id,
            Ticket.diner_session_id == Conversation.diner_session_id,
            Ticket.created_at >= Conversation.created_at,
        )
        .exists()
    )
    first = (
        select(func.left(opening.message, 120))
        .where(opening.tenant_id == tx.tenant_id, opening.conversation_id == Conversation.id)
        .order_by(opening.number)
        .limit(1)
        .scalar_subquery()
    )
    query = (
        select(
            Conversation.id,
            DiningTable.label.label("table"),
            Conversation.created_at.label("started_at"),
            func.count(ChatTurn.id).label("turns"),
            func.count(ChatTurn.id).filter(ChatTurn.state == "failed").label("failed"),
            ticket.label("handed_over"),
            func.sum(ChatTurn.cost_nano_usd).label("cost_nano_usd"),
            first.label("first_message"),
        )
        .join(ChatTurn, turn)
        .join(TableSession, TableSession.id == Conversation.table_session_id)
        .join(DiningTable, DiningTable.id == TableSession.table_id)
        .where(Conversation.tenant_id == tx.tenant_id)
        .group_by(Conversation.id, DiningTable.label)
        .order_by(Conversation.created_at.desc(), Conversation.id)
        .limit(50)
    )
    if before:
        query = query.where(Conversation.created_at < before)
    tenant = await tx.db.get_one(Tenant, tx.tenant_id)
    return ChatsOut(
        timezone=tenant.timezone,
        chats=[ChatOut.model_validate(dict(r._mapping)) for r in await tx.db.execute(query)],
    )


class TurnOut(BaseModel):
    number: int
    message: str
    state: str
    skill: str | None
    error: str | None
    seconds: float | None
    input_tokens: int
    output_tokens: int
    cost_nano_usd: int
    steps: list[dict[str, Any]]
    shown: list[dict[str, Any]]  # what the guest saw, in order


class ChatApproval(BaseModel):
    action: str
    status: str
    outcome: str | None
    reason: str
    source: str
    created_at: datetime
    decided_at: datetime | None
    about: dict[str, Any]


class ChatTicket(BaseModel):
    kind: Literal["person", "complaint", "refund"]
    message: str
    created_at: datetime
    closed_at: datetime | None


class ChatDetail(BaseModel):
    id: uuid.UUID
    table: str
    started_at: datetime
    timezone: str
    turns: list[TurnOut]
    approvals: list[ChatApproval]
    tickets: list[ChatTicket]


@router.get("/chats/{chat_id}")
async def one_chat(chat_id: uuid.UUID, tx: StaffTx) -> ChatDetail:
    """Every step of every turn. Who looked is written down."""
    tx.require_owner()
    row = (
        await tx.db.execute(
            select(Conversation, DiningTable.label)
            .join(TableSession, TableSession.id == Conversation.table_session_id)
            .join(DiningTable, DiningTable.id == TableSession.table_id)
            .where(Conversation.tenant_id == tx.tenant_id, Conversation.id == chat_id)
        )
    ).one_or_none()
    if row is None:
        raise not_found("Chat")
    chat, label = row
    turns = await tx.db.scalars(
        select(ChatTurn)
        .where(ChatTurn.tenant_id == tx.tenant_id, ChatTurn.conversation_id == chat.id)
        .order_by(ChatTurn.number)
    )
    shown: dict[int, list[dict[str, Any]]] = {}
    for event in await tx.db.scalars(
        select(ChatEvent)
        .where(ChatEvent.tenant_id == tx.tenant_id, ChatEvent.conversation_id == chat.id)
        .order_by(ChatEvent.seq)
    ):
        if event.kind != "guest":
            shown.setdefault(event.data.get("turn", 0), []).append(
                {"kind": event.kind, **event.data}
            )
    since = chat.created_at - timedelta(seconds=1)
    asked = list(
        await tx.db.scalars(
            select(Approval)
            .where(
                Approval.tenant_id == tx.tenant_id,
                Approval.diner_session_id == chat.diner_session_id,
                Approval.created_at >= since,
            )
            .order_by(Approval.created_at)
        )
    )
    about = await names(tx.db, tx.tenant_id, asked)
    tickets = await tx.db.scalars(
        select(Ticket)
        .where(
            Ticket.tenant_id == tx.tenant_id,
            Ticket.diner_session_id == chat.diner_session_id,
            Ticket.created_at >= since,
        )
        .order_by(Ticket.created_at)
    )
    tenant = await tx.db.get_one(Tenant, tx.tenant_id)
    result = ChatDetail(
        id=chat.id,
        table=label,
        started_at=chat.created_at,
        timezone=tenant.timezone,
        turns=[
            TurnOut(
                number=t.number,
                message=t.message,
                state=t.state,
                skill=t.skill,
                error=t.error,
                seconds=(t.finished_at - t.started_at).total_seconds()
                if t.finished_at and t.started_at
                else None,
                input_tokens=t.input_tokens,
                output_tokens=t.output_tokens,
                cost_nano_usd=t.cost_nano_usd,
                steps=t.steps,
                shown=shown.get(t.number, []),
            )
            for t in turns
        ],
        approvals=[
            ChatApproval(
                action=a.action,
                status=a.status,
                outcome=a.outcome,
                reason=a.reason,
                source=a.source,
                created_at=a.created_at,
                decided_at=a.decided_at,
                about=about[a.id],
            )
            for a in asked
        ],
        tickets=[
            ChatTicket(
                kind=k.kind, message=k.message, created_at=k.created_at, closed_at=k.closed_at
            )
            for k in tickets
        ],
    )
    tx.audit("chat.viewed", "conversation", chat.id)
    return result
