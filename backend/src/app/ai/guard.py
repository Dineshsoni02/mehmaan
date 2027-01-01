"""Limits around every model call: on or off, money, time, retries, and a circuit breaker."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.ai.model import Ask, Brain, ModelError, OnText, Reply
from app.config import Settings
from app.db import Database
from app.models import AiSpend, Tenant

log = logging.getLogger("app.ai")
NANO = 1_000_000_000
Status = Literal["off", "unavailable", "on"]
TRIES = 2
BREAK_AFTER = 3  # failed calls in a row
BREAK_FOR_S = 30.0


class Unavailable(Exception):  # noqa: N818 - a state the caller handles, not a fault
    """The assistant cannot answer now. `reason` is for logs and the staff screen."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def cost_nano_usd(settings: Settings, model: str, input_tokens: int, output_tokens: int) -> int:
    """Cached input is cheaper than this counts, so the cap is reached a little early."""
    per_input, per_output = settings.ai_prices[model]
    per_token = Decimal(NANO) / 1_000_000
    # Writing to the cache costs a quarter more than plain input.
    return int(
        (input_tokens * per_input * Decimal("1.25") + output_tokens * per_output) * per_token
    )


class Guard:
    """Shared by all restaurants in this process. Spending is counted for each in the database."""

    def __init__(self, brain: Brain | None, db: Database, settings: Settings) -> None:
        self.brain = brain
        self._db = db
        self._settings = settings
        self._failures = 0
        self._closed_until = 0.0

    @property
    def configured(self) -> bool:
        return self.brain is not None and self._settings.ai_enabled

    def check_breaker(self) -> None:
        if time.monotonic() < self._closed_until:
            raise Unavailable("provider_down")

    async def status(self, tenant_id: uuid.UUID) -> Status:
        """`off`: nobody offers it. `unavailable`: normally there, not now. `on`."""
        if not self.configured:
            return "off"
        async with self._db.tenant_tx(tenant_id) as s:
            if not await s.scalar(select(Tenant.ai_enabled).where(Tenant.id == tenant_id)):
                return "off"
            used = await s.scalar(
                select(AiSpend.spent_nano_usd + AiSpend.held_nano_usd).where(
                    AiSpend.tenant_id == tenant_id, AiSpend.day == datetime.now(UTC).date()
                )
            )
        return self.state(enabled=True, used_nano_usd=used or 0)

    def state(self, *, enabled: bool, used_nano_usd: int) -> Status:
        if not self.configured or not enabled:
            return "off"
        broken = time.monotonic() < self._closed_until
        return "unavailable" if broken or used_nano_usd >= self._cap else "on"

    @property
    def _cap(self) -> int:
        return self._settings.ai_daily_cap_cents * NANO // 100

    async def _hold(self, tenant_id: uuid.UUID, today: date, amount: int) -> None:
        """Set the most this call can cost aside before making it. One statement, so calls
        that run at the same time cannot pass the cap together."""
        async with self._db.tenant_tx(tenant_id) as s:
            if not await s.scalar(select(Tenant.ai_enabled).where(Tenant.id == tenant_id)):
                raise Unavailable("switched_off")
            await s.execute(
                pg_insert(AiSpend).values(tenant_id=tenant_id, day=today).on_conflict_do_nothing()
            )
            held = await s.scalar(
                update(AiSpend)
                .where(
                    AiSpend.tenant_id == tenant_id,
                    AiSpend.day == today,
                    AiSpend.spent_nano_usd + AiSpend.held_nano_usd + amount <= self._cap,
                )
                .values(held_nano_usd=AiSpend.held_nano_usd + amount, calls=AiSpend.calls + 1)
                .returning(AiSpend.calls)
            )
        if held is None:
            raise Unavailable("daily_cap")

    async def _settle(self, tenant_id: uuid.UUID, day: date, held: int, spent: int) -> None:
        async with self._db.tenant_tx(tenant_id) as s:
            await s.execute(
                update(AiSpend)
                .where(
                    AiSpend.tenant_id == tenant_id,
                    AiSpend.day == day,
                )
                .values(
                    held_nano_usd=AiSpend.held_nano_usd - held,
                    spent_nano_usd=AiSpend.spent_nano_usd + spent,
                )
            )

    async def ask(
        self, tenant_id: uuid.UUID, ask: Ask, on_text: OnText | None = None
    ) -> tuple[Reply, int]:
        """The reply and what it cost. Raises `Unavailable` and nothing else."""
        if not self.configured or self.brain is None:
            raise Unavailable("not_configured")
        model = self.brain.model_for(ask.role)
        most = cost_nano_usd(
            self._settings, model, ask.size_bytes(), self._settings.ai_max_output_tokens
        )
        said = False

        async def relay(text: str) -> None:
            nonlocal said
            said = True
            if on_text:
                await on_text(text)

        for attempt in range(1, TRIES + 1):
            self.check_breaker()
            today = datetime.now(UTC).date()
            await self._hold(tenant_id, today, most)
            # A call that broke off may still be charged, so it counts in full.
            spent = most
            try:
                async with asyncio.timeout(self._settings.ai_call_timeout_s):
                    reply = await self.brain.ask(ask, relay)
                spent = cost_nano_usd(
                    self._settings, reply.model, reply.input_tokens, reply.output_tokens
                )
                self._failures = 0
                return reply, spent
            except (ModelError, TimeoutError) as exc:
                kind = exc.kind if isinstance(exc, ModelError) else "timeout"
                again = exc.again if isinstance(exc, ModelError) else True
                if kind == "connection" or kind.startswith("http_"):
                    spent = 0  # refused before any work
                self._failures += 1
                if self._failures >= BREAK_AFTER:
                    self._closed_until = time.monotonic() + BREAK_FOR_S
                log.error(
                    "model call failed",
                    extra={"kind": kind, "attempt": attempt, "role": ask.role, "model": model},
                )
                # Words the diner has already seen cannot be taken back, so no second try then.
                if not again or said or attempt == TRIES:
                    raise Unavailable(kind) from exc
                await asyncio.sleep(0.3 * attempt)
            finally:
                await asyncio.shield(self._settle(tenant_id, today, most, spent))
        raise AssertionError("unreachable")
