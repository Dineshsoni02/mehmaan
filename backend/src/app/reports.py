"""What the owner's report shows. Each number is defined here and nowhere else.

- Orders per day, busy hours, top dishes: every order that was sent, in the restaurant's time.
- Assistant share: orders from a phone that had written to the assistant before, of all orders.
- Assistant completion: chats with an order or an answer at the end and no request for a
  person, of all chats.
- Turned down: orders that staff rejected, did not answer in time, or cancelled, of all.
- Time to accept: from the order being sent to staff accepting it.

Chats are deleted after a while, and when a guest asks for it, so the assistant's numbers
only know the chats that are still there. `chat_days` says how far back that is.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class Day(BaseModel):
    day: date
    orders: int


class TopItem(BaseModel):
    name_en: str
    name_hi: str
    quantity: int


class Report(BaseModel):
    timezone: str
    first_day: date
    last_day: date
    days: list[Day]
    hours: list[int]  # 24 numbers, from midnight
    top: list[TopItem]
    orders: int
    accepted: int
    rejected: int
    timed_out: int
    cancelled_by_staff: int
    accept_median_s: int | None
    accept_p90_s: int | None
    chat_days: int
    orders_with_assistant: int
    chats: int
    chats_completed: int
    handoffs: dict[str, int]
    ai_cost_nano_usd: int


_IN = "o.tenant_id = :t AND o.submitted_at >= :since AND o.submitted_at < :until"
_DAYS = text(
    f"""SELECT (o.submitted_at AT TIME ZONE :zone)::date, count(*) FROM orders o
    WHERE {_IN} GROUP BY 1"""  # noqa: S608
)
_HOURS = text(
    f"""SELECT extract(hour FROM o.submitted_at AT TIME ZONE :zone)::int, count(*)
    FROM orders o WHERE {_IN} GROUP BY 1"""  # noqa: S608
)
# By dish, under the name it was last sold as.
_TOP = text(
    f"""SELECT (array_agg(i.name_en ORDER BY o.submitted_at DESC))[1],
        (array_agg(i.name_hi ORDER BY o.submitted_at DESC))[1], sum(i.quantity)
    FROM orders o JOIN order_items i ON i.tenant_id = o.tenant_id AND i.order_id = o.id
    WHERE {_IN} AND o.state NOT IN ('rejected', 'cancelled')
    GROUP BY i.menu_item_id ORDER BY 3 DESC, 1 LIMIT 8"""  # noqa: S608
)
_COUNTS = text(
    f"""SELECT count(*),
        count(*) FILTER (WHERE o.state IN ('accepted', 'preparing', 'ready', 'served')),
        count(*) FILTER (WHERE o.state = 'rejected' AND o.close_reason <> 'timed_out'),
        count(*) FILTER (WHERE o.state = 'rejected' AND o.close_reason = 'timed_out'),
        count(*) FILTER (WHERE o.state = 'cancelled' AND o.close_reason <> 'diner_cancelled'),
        count(*) FILTER (WHERE EXISTS (
            SELECT 1 FROM conversations c
            JOIN chat_turns x ON x.tenant_id = c.tenant_id AND x.conversation_id = c.id
            WHERE c.tenant_id = o.tenant_id AND c.diner_session_id = o.diner_session_id
                AND x.created_at < o.submitted_at))
    FROM orders o WHERE {_IN}"""  # noqa: S608
)
_ACCEPT = text(
    f"""SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY s),
        percentile_cont(0.9) WITHIN GROUP (ORDER BY s)
    FROM (SELECT extract(epoch FROM e.at - o.submitted_at) AS s FROM orders o
        JOIN order_events e ON e.tenant_id = o.tenant_id AND e.order_id = o.id
            AND e.to_state = 'accepted'
        WHERE {_IN}) AS waits"""  # noqa: S608
)
_CHATS = text(
    """SELECT count(*), count(*) FILTER (WHERE NOT handed_over AND (ordered OR last = 'done'))
    FROM (SELECT
        (SELECT x.state FROM chat_turns x
            WHERE x.tenant_id = c.tenant_id AND x.conversation_id = c.id
            ORDER BY x.number DESC LIMIT 1) AS last,
        EXISTS (SELECT 1 FROM tickets k WHERE k.tenant_id = c.tenant_id
            AND k.diner_session_id = c.diner_session_id
            AND k.created_at >= c.created_at) AS handed_over,
        EXISTS (SELECT 1 FROM orders o WHERE o.tenant_id = c.tenant_id
            AND o.diner_session_id = c.diner_session_id
            AND o.submitted_at >= c.created_at) AS ordered
        FROM conversations c
        WHERE c.tenant_id = :t AND c.created_at >= :since AND c.created_at < :until) AS chats
    WHERE last IS NOT NULL"""
)
_HANDOFFS = text(
    """SELECT k.kind, count(*) FROM tickets k
    WHERE k.tenant_id = :t AND k.created_at >= :since AND k.created_at < :until GROUP BY 1"""
)
_COST = text(
    """SELECT coalesce(sum(spent_nano_usd), 0) FROM ai_spend a
    WHERE a.tenant_id = :t AND a.day >= :first AND a.day <= :last"""
)


async def report(
    db: AsyncSession, tenant_id: uuid.UUID, zone: str, days: int, chat_days: int, now: datetime
) -> Report:
    here = ZoneInfo(zone)
    last = now.astimezone(here).date()
    first = last - timedelta(days=days - 1)
    span = {
        "t": tenant_id,
        "since": datetime.combine(first, time(), here),
        "until": datetime.combine(last + timedelta(days=1), time(), here),
    }
    with_zone = {**span, "zone": zone}
    per_day = {r[0]: r[1] for r in await db.execute(_DAYS, with_zone)}
    per_hour = {r[0]: r[1] for r in await db.execute(_HOURS, with_zone)}
    top = (await db.execute(_TOP, span)).all()
    counts = (await db.execute(_COUNTS, span)).one()
    waits = (await db.execute(_ACCEPT, span)).one()
    chats = (await db.execute(_CHATS, span)).one()
    handoffs = {r[0]: r[1] for r in await db.execute(_HANDOFFS, span)}
    # Spending is kept by UTC day, so its edges differ by some hours from the rest.
    cost = await db.scalar(_COST, {"t": tenant_id, "first": first, "last": now.astimezone(UTC)})
    return Report(
        timezone=zone,
        first_day=first,
        last_day=last,
        days=[
            Day(day=d, orders=per_day.get(d, 0))
            for d in (first + timedelta(days=n) for n in range(days))
        ],
        hours=[per_hour.get(h, 0) for h in range(24)],
        top=[TopItem(name_en=r[0], name_hi=r[1], quantity=r[2]) for r in top],
        orders=counts[0],
        accepted=counts[1],
        rejected=counts[2],
        timed_out=counts[3],
        cancelled_by_staff=counts[4],
        accept_median_s=None if waits[0] is None else round(waits[0]),
        accept_p90_s=None if waits[1] is None else round(waits[1]),
        chat_days=chat_days,
        orders_with_assistant=counts[5],
        chats=chats[0],
        chats_completed=chats[1],
        handoffs={kind: handoffs.get(kind, 0) for kind in ("person", "complaint", "refund")},
        ai_cost_nano_usd=int(cost or 0),
    )
