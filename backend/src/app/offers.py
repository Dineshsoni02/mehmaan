"""Offers. The owner makes them; this file alone decides what one is worth."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Offer
from app.money import percent_of

Problem = Literal["expired", "not_applicable", "below_minimum"]


def worth(
    offer: Offer, lines: Iterable[tuple[uuid.UUID, int]], now: datetime
) -> tuple[int, Problem | None]:
    """The discount in paise for a cart given as (category, line total), or why there is none."""
    lines = list(lines)
    if not offer.active or not offer.starts_at <= now < offer.ends_at:
        return 0, "expired"
    counted = sum(t for c, t in lines if offer.category_id in (None, c))
    if counted <= 0:
        return 0, "not_applicable"
    if sum(t for _, t in lines) < offer.min_subtotal_paise:
        return 0, "below_minimum"
    if offer.percent_bp is not None:
        discount = percent_of(counted, offer.percent_bp)
    else:
        discount = offer.amount_paise or 0
    return min(discount, counted, offer.max_discount_paise or discount), None


async def running(db: AsyncSession, tenant_id: uuid.UUID) -> list[Offer]:
    now = datetime.now(UTC)
    rows = await db.scalars(
        select(Offer)
        .where(
            Offer.tenant_id == tenant_id,
            Offer.active,
            Offer.starts_at <= now,
            Offer.ends_at > now,
        )
        .order_by(Offer.ends_at, Offer.id)
        .limit(20)
    )
    return list(rows)
