"""Actions that staff must approve: asking, deciding, and doing it once.

The row in `approvals` is the truth. `approval_flow.py` walks through the steps and waits,
but it cannot do anything that the row does not allow. Nothing here uses the model, so it
works the same with the assistant switched off.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.chat import add_event
from app.db import Database
from app.errors import AppError, not_found
from app.events import emit
from app.menu import is_available, load_groups
from app.models import (
    Approval,
    AuditLog,
    ChatTurn,
    Conversation,
    MenuItem,
    Order,
    TableSession,
    Tenant,
)
from app.order_states import Actor, State
from app.orders import add_gift, lock_order, move

CANCEL = "cancel_accepted_order"
GIFT = "give_item"
Source = Literal["tap", "assistant"]
MAX_GIFT_REQUESTS = 3  # per visit


class Status(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"  # decided, not done yet
    EXECUTED = "executed"
    REJECTED = "rejected"
    EXPIRED = "expired"
    STOPPED = "stopped"  # the world changed, see `outcome`


class CancelArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: uuid.UUID


class GiftArgs(BaseModel):
    """The price is what staff saw when they decided. If it changes, they are asked again."""

    model_config = ConfigDict(extra="forbid")

    menu_item_id: uuid.UUID
    price_paise: int


def fingerprint(action: str, args: dict[str, Any]) -> bytes:
    canonical = json.dumps([action, args], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).digest()


def _audit(
    db: AsyncSession, row: Approval, what: str, actor: Actor, actor_id: uuid.UUID | None
) -> None:
    db.add(
        AuditLog(
            tenant_id=row.tenant_id,
            actor_type=actor,
            actor_id=actor_id,
            action=f"approval.{what}",
            subject_type="approval",
            subject_id=row.id,
            detail={
                "action": row.action,
                "args": row.args,
                "args_hash": row.args_hash.hex(),
                "source": row.source,
                **({"outcome": row.outcome} if row.outcome else {}),
            },
        )
    )


async def _announce(db: AsyncSession, row: Approval) -> None:
    await emit(
        db,
        row.tenant_id,
        "approval",
        order_id=row.order_id,
        table_session_id=row.table_session_id,
    )


# --- Asking ----------------------------------------------------------------


async def ask_to_cancel(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    diner_session_id: uuid.UUID,
    table_session_id: uuid.UUID,
    order_id: uuid.UUID,
    source: Source,
    reason: str = "",
) -> Approval:
    order = await lock_order(db, tenant_id, order_id)
    if order is None or order.table_session_id != table_session_id:
        raise not_found("Order")
    if order.diner_session_id != diner_session_id:
        raise AppError(403, "not_your_order", "Only the phone that sent it can cancel it.")
    if order.state not in (State.ACCEPTED, State.PREPARING):
        raise AppError(409, "ask_staff", "Ask staff to cancel this.", state=order.state)
    return await _ask(
        db,
        tenant_id,
        action=CANCEL,
        args=CancelArgs(order_id=order_id),
        order_id=order_id,
        diner_session_id=diner_session_id,
        table_session_id=table_session_id,
        source=source,
        reason=reason,
    )


async def ask_for_gift(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    diner_session_id: uuid.UUID,
    table_session_id: uuid.UUID,
    item: MenuItem,
    source: Source,
    reason: str,
) -> Approval:
    groups = (await load_groups(db, tenant_id, [item.id])).get(item.id, [])
    if any(g.min_select > 0 for g in groups):
        raise AppError(422, "gift_needs_choice", "This dish needs a choice. Ask staff.")
    asked = await db.scalar(
        select(func.count())
        .select_from(Approval)
        .where(
            Approval.tenant_id == tenant_id,
            Approval.table_session_id == table_session_id,
            Approval.action == GIFT,
        )
    )
    if (asked or 0) >= MAX_GIFT_REQUESTS:
        raise AppError(409, "too_many_requests", "Staff have been asked often enough.")
    args = GiftArgs(menu_item_id=item.id, price_paise=item.price_paise)
    if why := await _gift_problem(db, tenant_id, table_session_id, args):
        raise AppError(409, why, "That cannot be given.")
    return await _ask(
        db,
        tenant_id,
        action=GIFT,
        args=args,
        order_id=None,
        diner_session_id=diner_session_id,
        table_session_id=table_session_id,
        source=source,
        reason=reason,
    )


async def _ask(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    action: str,
    args: BaseModel,
    order_id: uuid.UUID | None,
    diner_session_id: uuid.UUID,
    table_session_id: uuid.UUID,
    source: Source,
    reason: str,
) -> Approval:
    # One question at a time per visit and action, so a second tap finds the first one.
    await db.scalar(
        select(TableSession.id)
        .where(TableSession.tenant_id == tenant_id, TableSession.id == table_session_id)
        .with_for_update(key_share=True)
    )
    open_one: Approval | None = await db.scalar(
        select(Approval).where(
            Approval.tenant_id == tenant_id,
            Approval.table_session_id == table_session_id,
            Approval.action == action,
            Approval.order_id.is_not_distinct_from(order_id),
            Approval.status.in_((Status.PENDING, Status.APPROVED)),
        )
    )
    if open_one:
        return open_one
    tenant = await db.get_one(Tenant, tenant_id)
    saved = args.model_dump(mode="json")
    row = Approval(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        created_at=datetime.now(UTC),
        action=action,
        args=saved,
        args_hash=fingerprint(action, saved),
        status=Status.PENDING,
        thread_id=uuid.uuid4(),
        order_id=order_id,
        diner_session_id=diner_session_id,
        table_session_id=table_session_id,
        source=source,
        reason=reason.strip()[:300],
        expires_at=datetime.now(UTC) + timedelta(seconds=tenant.approval_timeout_s),
    )
    db.add(row)
    await db.flush()
    _audit(db, row, "asked", Actor.DINER, diner_session_id)
    await _announce(db, row)
    return row


# --- Deciding --------------------------------------------------------------


async def decide(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    approval_id: uuid.UUID,
    *,
    approve: bool,
    args_hash: bytes,
    staff_user_id: uuid.UUID,
) -> Approval:
    """Compare-and-set: of two people who answer at once, one decides and the other is told."""
    now = datetime.now(UTC)
    mine = (Approval.tenant_id == tenant_id, Approval.id == approval_id)
    row: Approval | None = await db.scalar(
        update(Approval)
        .where(
            *mine,
            Approval.status == Status.PENDING,
            Approval.expires_at > now,
            Approval.args_hash == args_hash,
        )
        .values(
            status=Status.APPROVED if approve else Status.REJECTED,
            decided_at=now,
            decided_by=staff_user_id,
        )
        .returning(Approval)
    )
    if row is None:
        found = await db.scalar(select(Approval).where(*mine))
        if found is None:
            raise not_found("Request")
        if found.status == Status.PENDING and found.expires_at > now:
            raise AppError(409, "request_differs", "This is not what was asked for.")
        status = Status.EXPIRED if found.status == Status.PENDING else found.status
        raise AppError(409, "already_decided", "This has been answered.", now=status)
    _audit(db, row, row.status, Actor.STAFF, staff_user_id)
    await _announce(db, row)
    return row


async def expire_old(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    now = datetime.now(UTC)
    rows = (
        await db.scalars(
            update(Approval)
            .where(
                Approval.tenant_id == tenant_id,
                Approval.status == Status.PENDING,
                Approval.expires_at <= now,
            )
            .values(status=Status.EXPIRED, decided_at=now)
            .returning(Approval)
        )
    ).all()
    for row in rows:
        _audit(db, row, "expired", Actor.SYSTEM, None)
        await _announce(db, row)
    return len(rows)


# --- Is it still right? ----------------------------------------------------


async def problem(db: AsyncSession, row: Approval) -> str | None:
    """Why the approved action must not happen any more. None: it may."""
    if row.action == CANCEL:
        order = await db.scalar(
            select(Order)
            .where(Order.tenant_id == row.tenant_id, Order.id == row.order_id)
            .execution_options(populate_existing=True)
        )
        if order is None or order.state in (State.CANCELLED, State.REJECTED):
            return "order_closed"
        return None if order.state in (State.ACCEPTED, State.PREPARING) else "order_ready"
    args = GiftArgs.model_validate(row.args)
    return await _gift_problem(db, row.tenant_id, row.table_session_id, args)


async def _gift_problem(
    db: AsyncSession, tenant_id: uuid.UUID, table_session_id: uuid.UUID, args: GiftArgs
) -> str | None:
    visit = await db.get_one(TableSession, table_session_id, populate_existing=True)
    if visit.closed_at is not None:
        return "visit_ended"
    item = await db.scalar(
        select(MenuItem)
        .where(MenuItem.tenant_id == tenant_id, MenuItem.id == args.menu_item_id)
        .execution_options(populate_existing=True)
    )
    if item is None or not is_available(item):
        return "sold_out"
    if item.price_paise != args.price_paise:
        return "price_changed"
    tenant = await db.get_one(Tenant, tenant_id, populate_existing=True)
    given = await db.scalars(
        select(Approval.args).where(
            Approval.tenant_id == tenant_id,
            Approval.table_session_id == table_session_id,
            Approval.action == GIFT,
            Approval.status == Status.EXECUTED,
        )
    )
    spent = sum(int(a["price_paise"]) for a in given)
    return "over_limit" if spent + args.price_paise > tenant.goodwill_limit_paise else None


# --- Doing it --------------------------------------------------------------


async def read(db: Database, tenant_id: uuid.UUID, approval_id: uuid.UUID) -> Approval:
    async with db.tenant_tx(tenant_id) as s:
        return await s.get_one(Approval, approval_id)


async def recheck(db: Database, tenant_id: uuid.UUID, approval_id: uuid.UUID) -> str | None:
    async with db.tenant_tx(tenant_id) as s:
        row = await s.get_one(Approval, approval_id)
        if row.status == Status.EXECUTED:
            return None  # a repeat after a crash: `execute` will find it done
        if row.status != Status.APPROVED:
            return "not_approved"
        return await problem(s, row)


async def execute(
    db: Database, tenant_id: uuid.UUID, approval_id: uuid.UUID, action: str, args: dict[str, Any]
) -> str | None:
    """Do the approved thing, in the same transaction that marks it done. So it happens once
    or not at all, however often this is called. Returns why it was not done, or None."""
    async with db.tenant_tx(tenant_id) as s:
        row = await s.get_one(Approval, approval_id)
        # Locks in the order that `orders.py` prescribes, and only then the approval.
        order = None
        if row.order_id:
            order = await lock_order(s, tenant_id, row.order_id)
        else:
            await s.scalar(
                select(TableSession.id)
                .where(TableSession.tenant_id == tenant_id, TableSession.id == row.table_session_id)
                .with_for_update()
            )
        row = await s.get_one(Approval, approval_id, with_for_update=True, populate_existing=True)
        if row.status == Status.EXECUTED:
            return None
        if row.status != Status.APPROVED or fingerprint(action, args) != row.args_hash:
            return "not_approved"
        if row.action == GIFT:
            await s.scalar(
                select(MenuItem.id)
                .where(
                    MenuItem.tenant_id == tenant_id,
                    MenuItem.id == GiftArgs.model_validate(row.args).menu_item_id,
                )
                .with_for_update()
            )
        if why := await problem(s, row):
            return why
        row.status = Status.EXECUTED
        await s.flush()
        if order is not None:
            await move(
                s,
                order,
                State.CANCELLED,
                actor=Actor.STAFF,
                actor_id=row.decided_by,
                reason="diner_asked",
            )
        else:
            gift = GiftArgs.model_validate(row.args)
            await add_gift(
                s,
                tenant_id,
                table_session_id=row.table_session_id,
                diner_session_id=row.diner_session_id,
                menu_item_id=gift.menu_item_id,
                staff_user_id=row.decided_by,
            )
        _audit(s, row, "executed", Actor.STAFF, row.decided_by)
        return None


async def finish(
    db: Database, tenant_id: uuid.UUID, approval_id: uuid.UUID, why: str | None
) -> None:
    """Tell the guest how it ended. Only the first call says something."""
    async with db.tenant_tx(tenant_id) as s:
        row = await s.get_one(Approval, approval_id, with_for_update=True)
        if row.finished_at is not None or row.status == Status.PENDING:
            return
        if row.status == Status.APPROVED:
            row.status, row.outcome = Status.STOPPED, why or "failed"
            _audit(s, row, "stopped", Actor.SYSTEM, None)
        row.finished_at = datetime.now(UTC)
        talk = await s.scalar(
            select(Conversation).where(
                Conversation.tenant_id == tenant_id,
                Conversation.diner_session_id == row.diner_session_id,
            )
        )
        if talk:
            turn = await s.scalar(
                select(func.max(ChatTurn.number)).where(
                    ChatTurn.tenant_id == tenant_id, ChatTurn.conversation_id == talk.id
                )
            )
            about = await names(s, tenant_id, [row])
            await add_event(
                s,
                tenant_id,
                talk.id,
                "approval",
                turn=turn or 0,
                action=row.action,
                status=row.status,
                outcome=row.outcome,
                **about[row.id],
            )
        await _announce(s, row)


async def names(
    db: AsyncSession, tenant_id: uuid.UUID, rows: list[Approval]
) -> dict[uuid.UUID, dict[str, Any]]:
    """What each request is about, in words for a person."""
    rounds: dict[uuid.UUID, int] = {
        row.id: row.round
        for row in await db.execute(
            select(Order.id, Order.round).where(
                Order.tenant_id == tenant_id, Order.id.in_({r.order_id for r in rows})
            )
        )
    }
    dishes = {
        str(i.id): i
        for i in await db.scalars(
            select(MenuItem).where(
                MenuItem.tenant_id == tenant_id,
                MenuItem.id.in_({r.args.get("menu_item_id") for r in rows}),
            )
        )
    }
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for r in rows:
        dish = dishes.get(r.args.get("menu_item_id", ""))
        out[r.id] = {
            "round": rounds.get(r.order_id) if r.order_id else None,
            "dish_en": dish.name_en if dish else None,
            "dish_hi": dish.name_hi if dish else None,
        }
    return out
