"""Background work, as its own process: `python -m app.worker`.

Every second: close orders and requests that staff never answered. Every minute: tidy up. One
restaurant's failure is logged and does not stop the others.
"""

from __future__ import annotations

import asyncio
import logging
import signal
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import CursorResult, delete, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.ai.memory import forget
from app.approvals import expire_old
from app.config import Settings, get_settings
from app.db import Database
from app.erasure import Who, erase
from app.logs import configure_logging, tenant_id_var
from app.models import (
    Approval,
    Booking,
    Conversation,
    Customer,
    DinerSession,
    IdempotencyKey,
    Order,
    StreamEvent,
    TableSession,
    Tenant,
    TenantDirectory,
    WorkerHeartbeat,
)
from app.order_states import ACTIVE
from app.orders import time_out_waiting
from app.segments import sort_guests

log = logging.getLogger("app.worker")
STALE_AFTER = timedelta(seconds=15)


async def beat(db: Database) -> None:
    now = datetime.now(UTC)
    async with db.no_tenant_tx() as s:
        await s.execute(
            pg_insert(WorkerHeartbeat)
            .values(name="worker", beat_at=now)
            .on_conflict_do_update(index_elements=["name"], set_={"beat_at": now})
        )


async def worker_alive(db: Database) -> bool:
    async with db.no_tenant_tx() as s:
        last = await s.scalar(select(WorkerHeartbeat.beat_at))
    return last is not None and datetime.now(UTC) - last < STALE_AFTER


async def tidy(db: Database, tenant_id: uuid.UUID, settings: Settings) -> None:
    now = datetime.now(UTC)
    async with db.tenant_tx(tenant_id) as s:
        await s.execute(
            delete(StreamEvent).where(
                StreamEvent.tenant_id == tenant_id, StreamEvent.at < now - timedelta(days=1)
            )
        )
        await s.execute(
            delete(IdempotencyKey).where(
                IdempotencyKey.tenant_id == tenant_id,
                IdempotencyKey.created_at < now - timedelta(days=2),
            )
        )
        # Chats, with the assistant's memory of them, when they are old enough.
        old = select(Conversation).where(
            Conversation.tenant_id == tenant_id,
            Conversation.created_at < now - timedelta(days=settings.retain_chat_days),
        )
        chats = (await s.scalars(old.limit(200))).all()
        await forget(s, [c.thread_id for c in chats])
        for chat in chats:
            await s.delete(chat)
        # An approval's saved steps have done their work once the guest has been told.
        over = (
            await s.scalars(
                select(Approval)
                .where(
                    Approval.tenant_id == tenant_id,
                    Approval.thread_id.is_not(None),
                    Approval.finished_at < now - timedelta(days=1),
                )
                .limit(200)
            )
        ).all()
        await forget(s, [a.thread_id for a in over if a.thread_id])
        for approval in over:
            approval.thread_id = None
        await s.execute(
            update(Booking)
            .where(
                Booking.tenant_id == tenant_id,
                Booking.status == "requested",
                Booking.starts_at < now,
            )
            .values(status="expired")
        )
        await s.execute(
            delete(Booking).where(
                Booking.tenant_id == tenant_id,
                Booking.ends_at < now - timedelta(days=settings.retain_bookings_days),
            )
        )
        # Guests who have not been here for a long time.
        gone = await s.scalars(
            select(Customer.id)
            .where(
                Customer.tenant_id == tenant_id,
                Customer.last_seen_at < now - timedelta(days=settings.retain_customers_days),
            )
            .limit(100)
        )
        if ids := list(gone):
            await erase(s, tenant_id, Who(customers=ids))
        limit = await s.scalar(select(Tenant.high_value_paise).where(Tenant.id == tenant_id))
        if limit is not None:
            await sort_guests(s, tenant_id, limit, now)
        if settings.retain_records_days:
            before = now - timedelta(days=settings.retain_records_days)
            await s.execute(select(func.purge_records(before)))
        # A table nobody cleared: every phone's session has run out and nothing is cooking.
        closed = await s.execute(
            update(TableSession)
            .where(
                TableSession.tenant_id == tenant_id,
                TableSession.closed_at.is_(None),
                TableSession.opened_at < now - timedelta(hours=1),
                ~exists().where(
                    DinerSession.tenant_id == TableSession.tenant_id,
                    DinerSession.table_session_id == TableSession.id,
                    DinerSession.expires_at > now,
                ),
                ~exists().where(
                    Order.tenant_id == TableSession.tenant_id,
                    Order.table_session_id == TableSession.id,
                    Order.state.in_(ACTIVE),
                ),
            )
            .values(closed_at=now)
        )
    if isinstance(closed, CursorResult) and closed.rowcount:
        log.info("closed old table visits", extra={"count": closed.rowcount})


async def run_once(db: Database, settings: Settings, *, with_tidy: bool) -> None:
    async with db.no_tenant_tx() as s:
        tenants = (await s.scalars(select(TenantDirectory.tenant_id))).all()
    for tenant_id in tenants:
        tenant_id_var.set(str(tenant_id))
        try:
            async with db.tenant_tx(tenant_id) as s:
                count = await time_out_waiting(s, tenant_id)
            async with db.tenant_tx(tenant_id) as s:
                await expire_old(s, tenant_id)
            if count:
                log.warning("orders timed out", extra={"count": count})
            if with_tidy:
                await tidy(db, tenant_id, settings)
        except Exception:
            log.exception("work for one restaurant failed")
    tenant_id_var.set(None)
    await beat(db)


async def main() -> None:
    configure_logging()
    settings = get_settings()
    db = Database(settings)
    await db.assert_safe_role()
    stop = asyncio.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(name, stop.set)
    log.info("worker started")
    last_tidy = float("-inf")
    while not stop.is_set():
        due = time.monotonic() - last_tidy > 60
        try:
            await run_once(db, settings, with_tidy=due)
            if due:
                last_tidy = time.monotonic()
        except Exception:
            # The database is probably away. No heartbeat is written, so /readyz says so.
            log.exception("worker pass failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=1)
        except TimeoutError:
            continue
    await db.close()
    log.info("worker stopped")


if __name__ == "__main__":
    asyncio.run(main())
