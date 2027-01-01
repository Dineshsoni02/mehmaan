"""Works through chat messages, one at a time for each conversation.

A message is stored first and answered here afterwards, so closing the phone does not stop
an answer, and a second message waits for the first. If this process dies, the next one
finds the unfinished turn, says so to the guest, and goes on.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from sqlalchemy import func, select, update

from app.ai.chat import add_event
from app.ai.embed import Embedder
from app.ai.graph import Assistant, State
from app.ai.guard import Guard, Unavailable
from app.ai.memory import Memory
from app.ai.phrases import Lang
from app.ai.search import refresh
from app.ai.tools import Ctx
from app.config import Settings
from app.db import Database
from app.logs import tenant_id_var
from app.models import ChatTurn, Conversation, TenantDirectory

log = logging.getLogger("app.ai")
AT_ONCE = 8  # turns this process works on at the same time
SWEEP_S = 5.0
VECTORS_S = 60.0


class Runner:
    def __init__(
        self, db: Database, memory: Memory, guard: Guard, embedder: Embedder | None, s: Settings
    ) -> None:
        self._db = db
        self._memory = memory
        self._guard = guard
        self._embedder = embedder
        self._settings = s
        self._assistant = Assistant(guard, s)
        # Longer than a turn can take, so only a dead process lets it run out.
        self._lease = timedelta(seconds=s.ai_turn_timeout_s + 15)
        self._room = asyncio.Semaphore(AT_ONCE)
        self._tasks: set[asyncio.Task[None]] = set()
        self._sweeper: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._sweeper = asyncio.create_task(self._sweep())

    async def stop(self) -> None:
        for task in (self._sweeper, *self._tasks):
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    def kick(self, tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
        """Start working on a conversation, unless someone already is."""
        task = asyncio.create_task(self._work(tenant_id, conversation_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _sweep(self) -> None:
        """Turns that nobody is working on, because this process or another one died. Once a
        minute also the search vectors of new and changed dishes: the model takes about
        400 MB, and this process has it loaded already."""
        last_vectors = float("-inf")
        while True:
            try:
                due = self._embedder is not None and time.monotonic() - last_vectors > VECTORS_S
                if due:
                    last_vectors = time.monotonic()
                async with self._db.no_tenant_tx() as s:
                    tenants = (await s.scalars(select(TenantDirectory.tenant_id))).all()
                for tenant_id in tenants:
                    if due and self._embedder:
                        await refresh(self._db, self._embedder, tenant_id)
                    async with self._db.tenant_tx(tenant_id) as s:
                        waiting = (
                            await s.scalars(
                                select(ChatTurn.conversation_id)
                                .join(Conversation, Conversation.id == ChatTurn.conversation_id)
                                .where(
                                    ChatTurn.tenant_id == tenant_id,
                                    ChatTurn.state.in_(("queued", "running")),
                                    ChatTurn.created_at
                                    < datetime.now(UTC) - timedelta(seconds=SWEEP_S),
                                    func.coalesce(Conversation.busy_until, func.now())
                                    <= func.now(),
                                )
                                .distinct()
                            )
                        ).all()
                    for conversation_id in waiting:
                        self.kick(tenant_id, conversation_id)
            except Exception:
                log.exception("sweep for open chat turns failed")
            await asyncio.sleep(SWEEP_S)

    async def _work(self, tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
        tenant_id_var.set(str(tenant_id))
        async with self._room:
            try:
                while claimed := await self._claim(tenant_id, conversation_id):
                    await self._turn(tenant_id, *claimed)
            except Exception:
                log.exception("chat turn could not be stored")

    async def _claim(
        self, tenant_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> tuple[ChatTurn, Conversation] | None:
        now = datetime.now(UTC)
        async with self._db.tenant_tx(tenant_id) as s:
            talk = await s.scalar(
                select(Conversation)
                .where(Conversation.tenant_id == tenant_id, Conversation.id == conversation_id)
                .with_for_update()
            )
            if talk is None or (talk.busy_until and talk.busy_until > now):
                return None
            turns = (
                await s.scalars(
                    select(ChatTurn)
                    .where(
                        ChatTurn.tenant_id == tenant_id,
                        ChatTurn.conversation_id == conversation_id,
                        ChatTurn.state.in_(("queued", "running")),
                    )
                    .order_by(ChatTurn.number)
                )
            ).all()
            for left in [t for t in turns if t.state == "running"]:
                # Its process died in the middle. Part of an answer may be on the screen, so
                # it is not started again behind the guest's back.
                left.state, left.error, left.finished_at = "failed", "interrupted", now
                await add_event(
                    s, tenant_id, conversation_id, "failed", turn=left.number, code="interrupted"
                )
            turn = next((t for t in turns if t.state == "queued"), None)
            if turn is None:
                talk.busy_until = None
                return None
            turn.state, turn.started_at = "running", now
            talk.busy_until = now + self._lease
            return turn, talk

    async def _turn(self, tenant_id: uuid.UUID, turn: ChatTurn, talk: Conversation) -> None:
        ctx = Ctx(
            db=self._db,
            embedder=self._embedder,
            tenant_id=tenant_id,
            diner_session_id=talk.diner_session_id,
            table_session_id=talk.table_session_id,
            conversation_id=talk.id,
            turn=turn.number,
        )
        error: str | None = None
        state: dict[str, Any] = {}
        try:
            self._guard.check_breaker()
            async with (
                asyncio.timeout(self._settings.ai_turn_timeout_s),
                self._memory.of(tenant_id) as saver,
            ):
                graph = self._assistant.build(saver)
                asked = State(messages=[HumanMessage(turn.message)], lang=cast(Lang, turn.lang))
                thread: RunnableConfig = {
                    "configurable": {"thread_id": str(talk.thread_id)},
                    "recursion_limit": 60,
                }
                state = await graph.ainvoke(asked, thread, context=ctx, durability="exit")
        except Unavailable as exc:
            error = exc.reason
        except TimeoutError:
            error = "turn_timeout"
        except Exception as exc:
            log.exception("chat turn failed", extra={"turn": str(turn.id)})
            error = type(exc).__name__
        async with self._db.tenant_tx(tenant_id) as s:
            used = state.get("tokens", [0, 0])
            await s.execute(
                update(ChatTurn)
                .where(ChatTurn.tenant_id == tenant_id, ChatTurn.id == turn.id)
                .values(
                    state="failed" if error else "done",
                    error=error,
                    finished_at=datetime.now(UTC),
                    skill=state.get("skill"),
                    steps=state.get("trace", []),
                    input_tokens=used[0],
                    output_tokens=used[1],
                    cost_nano_usd=state.get("cost", 0),
                )
            )
            await s.execute(
                update(Conversation)
                .where(Conversation.tenant_id == tenant_id, Conversation.id == talk.id)
                .values(busy_until=None)
            )
            if error:
                log.error("assistant unavailable", extra={"reason": error})
                await add_event(
                    s, tenant_id, talk.id, "failed", turn=turn.number, code="unavailable"
                )
            else:
                await add_event(s, tenant_id, talk.id, "done", turn=turn.number)
