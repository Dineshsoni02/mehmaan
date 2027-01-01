"""Live updates: write an event in the same transaction as the change, wake the streams."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import contextmanager, suppress

import psycopg
from sqlalchemy import func, insert, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import Database
from app.errors import AppError
from app.models import StreamEvent, TenantCounter

log = logging.getLogger("app.events")
CHANNEL = "mehmaan_events"
MAX_STREAMS_PER_SESSION = 6
# Kinds that every table may hear about: dishes and offers, and the assistant's switch.
FOR_EVERYONE = ("menu", "assistant")


async def emit(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    kind: str,
    *,
    order_id: uuid.UUID | None = None,
    table_session_id: uuid.UUID | None = None,
) -> None:
    """Call this last in a transaction: it locks the tenant's counter until commit."""
    await db.flush()
    seq = (
        await db.execute(
            update(TenantCounter)
            .where(TenantCounter.tenant_id == tenant_id)
            .values(event_seq=TenantCounter.event_seq + 1)
            .returning(TenantCounter.event_seq)
        )
    ).scalar_one()
    await db.execute(
        insert(StreamEvent).values(
            tenant_id=tenant_id,
            seq=seq,
            kind=kind,
            order_id=order_id,
            table_session_id=table_session_id,
        )
    )
    # Postgres delivers this only if the transaction commits.
    await db.execute(
        text("SELECT pg_notify(:channel, :tenant)"), {"channel": CHANNEL, "tenant": str(tenant_id)}
    )


async def last_seq(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    """Read this before the data it goes with. Anything newer than the data then has a
    higher number and will still be streamed."""
    return (
        await db.scalar(select(TenantCounter.event_seq).where(TenantCounter.tenant_id == tenant_id))
        or 0
    )


class Hub:
    """One LISTEN connection per process, shared by every open stream."""

    def __init__(self, db: Database) -> None:
        self._db = db
        self._waiting: defaultdict[str, set[asyncio.Event]] = defaultdict(set)
        self._open: defaultdict[str, int] = defaultdict(int)
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._listen())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task

    async def _listen(self) -> None:
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(
                    self._db.url,
                    autocommit=True,
                    connect_timeout=self._db.connect_timeout,
                ) as conn:
                    await conn.execute(f"LISTEN {CHANNEL}")
                    self._wake_all()  # catch up on whatever was missed while away
                    async for note in conn.notifies():
                        for event in self._waiting.get(note.payload, ()):
                            event.set()
            except (psycopg.Error, OSError) as exc:
                log.warning("listen connection lost", extra={"error": type(exc).__name__})
            await asyncio.sleep(1)

    def _wake_all(self) -> None:
        for events in self._waiting.values():
            for event in events:
                event.set()

    def check_room(self, session_key: str) -> None:
        """Before the response starts, while a refusal can still be a proper 429."""
        if self._open.get(session_key, 0) >= MAX_STREAMS_PER_SESSION:
            raise AppError(429, "slow_down", "Too many open screens.", retry_after_s=5)

    @contextmanager
    def listening(self, key: str, session_key: str) -> Iterator[asyncio.Event]:
        """An event that is set whenever something new is announced for `key`."""
        wake = asyncio.Event()
        self._waiting[key].add(wake)
        self._open[session_key] += 1
        try:
            yield wake
        finally:
            self._waiting[key].discard(wake)
            if not self._waiting[key]:
                del self._waiting[key]
            self._open[session_key] -= 1
            if not self._open[session_key]:
                del self._open[session_key]

    async def stream(
        self,
        tenant_id: uuid.UUID,
        session_key: str,
        after: int,
        *,
        still_allowed: Callable[[AsyncSession], Awaitable[bool]],
        table_session_id: uuid.UUID | None,
        beat_s: float,
    ) -> AsyncIterator[str]:
        """Server-sent events after number `after`. With `table_session_id`, only what
        that table may know about: its own orders and menu changes.

        Every beat also reads the table, so a lost notification costs one beat at most,
        and re-checks the session, so signing out ends the stream.
        """
        with self.listening(str(tenant_id), session_key) as wake:
            yield "retry: 2000\n\n"
            while True:
                wake.clear()
                async with self._db.tenant_tx(tenant_id) as db:
                    if not await still_allowed(db):
                        yield "event: ended\ndata: {}\n\n"
                        return
                    newest = await last_seq(db, tenant_id)
                    oldest = await db.scalar(
                        select(func.min(StreamEvent.seq)).where(StreamEvent.tenant_id == tenant_id)
                    )
                    query = select(StreamEvent).where(
                        StreamEvent.tenant_id == tenant_id,
                        StreamEvent.seq > after,
                        StreamEvent.seq <= newest,
                    )
                    if table_session_id is not None:
                        query = query.where(
                            or_(
                                StreamEvent.table_session_id == table_session_id,
                                StreamEvent.kind.in_(FOR_EVERYONE),
                            )
                        )
                    rows = (await db.scalars(query.order_by(StreamEvent.seq).limit(500))).all()
                if after > newest or (after < newest and (oldest is None or oldest > after + 1)):
                    # Some of what this screen missed has been cleaned up: start afresh.
                    after = newest
                    yield f"id: {after}\nevent: reset\ndata: {{}}\n\n"
                elif rows:
                    for row in rows:
                        after = row.seq
                        data = json.dumps(
                            {
                                "kind": row.kind,
                                "order_id": str(row.order_id) if row.order_id else None,
                            }
                        )
                        yield f"id: {after}\nevent: change\ndata: {data}\n\n"
                    if len(rows) == 500:
                        continue
                    after = newest
                else:
                    after = newest
                    yield f"event: beat\nid: {after}\ndata: {{}}\n\n"
                with suppress(TimeoutError):
                    await asyncio.wait_for(wake.wait(), timeout=beat_s)
