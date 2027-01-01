"""Who is new, regular, lapsed or high value. Worked out again every minute by the worker.

A visit is a table visit with at least one order that staff accepted and nobody cancelled.
Only guests who asked to be remembered are looked at.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal, get_args

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

Segment = Literal["new", "regular", "lapsed", "high_value"]
SEGMENTS: tuple[Segment, ...] = get_args(Segment)

NEW_DAYS = 30
REGULAR_VISITS, REGULAR_DAYS = 3, 90
LAPSED_DAYS = 60
SPENT_DAYS = 180

_UPDATE = text(
    """
    WITH visit AS (
        SELECT d.customer_id, max(o.submitted_at) AS at,
            sum(o.total_paise) FILTER (
                WHERE o.submitted_at > :now - make_interval(days => :spent_days)
            ) AS spent
        FROM orders o
        JOIN diner_sessions d ON d.tenant_id = o.tenant_id AND d.id = o.diner_session_id
        WHERE o.tenant_id = :tenant AND d.customer_id IS NOT NULL
            AND o.state IN ('accepted', 'preparing', 'ready', 'served')
        GROUP BY d.customer_id, o.table_session_id
    ), guest AS (
        SELECT c.id, count(v.at) AS visits, max(v.at) AS last, coalesce(sum(v.spent), 0) AS spent,
            count(v.at) FILTER (
                WHERE v.at > :now - make_interval(days => :regular_days)
            ) AS recent
        FROM customers c LEFT JOIN visit v ON v.customer_id = c.id
        WHERE c.tenant_id = :tenant GROUP BY c.id
    ), sorted AS (
        SELECT id, visits, last, spent, array_remove(ARRAY[
            CASE WHEN visits = 1 AND last > :now - make_interval(days => :new_days)
                THEN 'new' END,
            CASE WHEN recent >= :regular_visits
                AND last > :now - make_interval(days => :lapsed_days) THEN 'regular' END,
            CASE WHEN last <= :now - make_interval(days => :lapsed_days) THEN 'lapsed' END,
            CASE WHEN spent >= :high_value THEN 'high_value' END
        ], NULL) AS segments FROM guest
    )
    UPDATE customers c
    SET visits = s.visits, last_visit_at = s.last, spent_paise = s.spent, segments = s.segments
    FROM sorted s
    WHERE c.id = s.id AND (c.visits, c.last_visit_at, c.spent_paise, c.segments)
        IS DISTINCT FROM (s.visits, s.last, s.spent, s.segments)
    """
)


async def sort_guests(
    db: AsyncSession, tenant_id: uuid.UUID, high_value_paise: int, now: datetime
) -> None:
    await db.execute(
        _UPDATE,
        {
            "tenant": tenant_id,
            "now": now,
            "high_value": high_value_paise,
            "new_days": NEW_DAYS,
            "regular_visits": REGULAR_VISITS,
            "regular_days": REGULAR_DAYS,
            "lapsed_days": LAPSED_DAYS,
            "spent_days": SPENT_DAYS,
        },
    )
