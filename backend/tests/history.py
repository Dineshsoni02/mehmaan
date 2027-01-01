"""A made-up past for a restaurant: the same every time, because the numbers come from a seed."""

from __future__ import annotations

import asyncio
import random
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.config import Settings
from app.customers import phone_hash
from app.db import Database
from app.private import Vault
from app.segments import sort_guests
from restaurant import Restaurant

# Made-up people. Numbers in this range belong to nobody we know of, and nothing is sent.
GUESTS = [
    ("Asha Test", True, [3, 10, 17, 24, 31, 38, 52], 6),
    ("Ravi Example", True, [5, 33, 61], 2),
    ("Meera Sample", False, [1, 8, 20], 1),
    ("Kabir Demo", True, [12], 1),
    ("", False, [4], 1),
    ("Farah Madeup", True, [75, 80], 3),
    ("Joseph Nobody", True, [95], 2),
    ("Lakshmi Testcase", False, [2, 6, 13, 27], 4),
]
POPULAR = [
    ("Butter naan", 9),
    ("Dal makhani", 7),
    ("Paneer butter masala", 6),
    ("Masala chai", 5),
    ("Kulfi", 4),
    ("Mutton rogan josh", 2),
]
HOURS = {12: 4, 13: 7, 14: 4, 16: 1, 17: 1, 18: 2, 19: 6, 20: 9, 21: 7, 22: 2}


def sent(
    rest: Restaurant,
    at: datetime,
    state: str = "served",
    reason: str | None = None,
    *,
    dish: str = "Kulfi",
    quantity: int = 1,
    waited_s: int | None = None,
    price: int = 100,
) -> uuid.UUID:
    """One order as it would be found later. Returns the phone's session."""
    session = uuid.uuid4()
    rest.sql(
        """
        WITH v AS (INSERT INTO table_sessions (tenant_id, table_id, opened_at, closed_at)
                VALUES (:t, :table, :at, :at) RETURNING id),
            d AS (INSERT INTO diner_sessions
                (id, tenant_id, table_session_id, token_hash, code_version, expires_at)
                SELECT :session, :t, id, :hash, 1, :at FROM v RETURNING id, table_session_id),
            c AS (INSERT INTO carts (tenant_id, diner_session_id, submitted_at)
                SELECT :t, id, :at FROM d RETURNING id),
            o AS (INSERT INTO orders (tenant_id, table_session_id, diner_session_id, cart_id,
                cart_version, number, round, state, close_reason, item_count, subtotal_paise,
                cgst_paise, sgst_paise, round_off_paise, total_paise, submitted_at, expires_at,
                state_changed_at)
                SELECT :t, d.table_session_id, d.id, c.id, 1, :number, 1, :state, :reason,
                    :q, :total, 0, 0, 0, :total, :at, :at, :at FROM d, c RETURNING id),
            e AS (INSERT INTO order_events (tenant_id, order_id, at, actor_type, to_state)
                SELECT :t, id, CAST(:accepted AS timestamptz), 'staff', 'accepted' FROM o
                WHERE CAST(:accepted AS timestamptz) IS NOT NULL)
        INSERT INTO order_items (tenant_id, order_id, menu_item_id, position, name_en, name_hi,
            diet, options, unit_price_paise, quantity, line_total_paise, tax_rate_bp)
        SELECT :t, o.id, :item, 0, :dish, m.name_hi, 'veg', '[]', :price, :q, :total, 500
            FROM o, menu_items m WHERE m.id = :item
        """,
        t=rest.tenant_id,
        session=session,
        table=rest.tables["4"],
        at=at,
        hash=session.bytes,
        number=session.int % 1_000_000_000,
        state=state,
        reason=reason,
        q=quantity,
        price=price,
        total=price * quantity,
        accepted=None if waited_s is None else at + timedelta(seconds=waited_s),
        item=rest.items[dish],
        dish=dish,
    )
    return session


def history(rest: Restaurant, settings: Settings, days: int = 90) -> None:
    """`settings` must point at the database that the restaurant is in."""
    dice = random.Random(7)
    zone = ZoneInfo("Asia/Kolkata")
    today = datetime.now(zone).replace(minute=0, second=0, microsecond=0)
    prices = dict(tuple(row) for row in rest.sql("SELECT name_en, price_paise FROM menu_items"))

    def one(ago: int, hour: int | None = None, much: int = 1) -> uuid.UUID | None:
        hour = hour or dice.choices(list(HOURS), list(HOURS.values()))[0]
        at = (today - timedelta(days=ago)).replace(hour=hour, minute=dice.randrange(60))
        if at > datetime.now(UTC):
            return None
        dish = dice.choices([d for d, _ in POPULAR], [n for _, n in POPULAR])[0]
        state, reason = dice.choices(
            [("served", None), ("rejected", "kitchen_busy"), ("rejected", "timed_out")], [94, 4, 2]
        )[0]
        return sent(
            rest,
            at,
            state,
            reason,
            dish=dish,
            quantity=much * dice.randint(1, 3),
            price=prices[dish],
            waited_s=None if reason else dice.randint(8, 95),
        )

    for ago in range(days):
        weekend = (today - timedelta(days=ago)).isoweekday() >= 6
        for _ in range(dice.randint(5, 9) if weekend else dice.randint(2, 6)):
            one(ago)

    vault = Vault(settings.data_key.get_secret_value())
    for n, (name, messages, visits, much) in enumerate(GUESTS):
        guest = uuid.uuid4()
        phone = f"+91999990{n:04d}"
        rest.sql(
            """
            WITH c AS (INSERT INTO customers (id, tenant_id, token_hash, name_sealed, phone_sealed,
                phone_hash, messages, diet, created_at, last_seen_at)
                VALUES (:id, :t, :hash, :name, :phone, :phone_hash, :messages, :diet, :at, now())
                RETURNING id)
            INSERT INTO consents (tenant_id, customer_id, at, purpose, granted, wording, lang)
            SELECT :t, c.id, :at, p, p = 'remember' OR :messages, 1, 'en'
            FROM c, unnest(ARRAY['remember', 'messages']) p WHERE p = 'remember' OR :messages
            """,
            id=guest,
            t=rest.tenant_id,
            hash=guest.bytes,
            name=vault.seal(name) if name else None,
            phone=vault.seal(phone) if messages else None,
            phone_hash=phone_hash(vault, rest.tenant_id, phone) if messages else None,
            messages=messages,
            diet="veg" if n % 3 == 0 else None,
            at=today - timedelta(days=max(visits)),
        )
        for ago in visits:
            session = one(ago, 19, much)
            rest.sql("UPDATE diner_sessions SET customer_id = :c WHERE id = :s", c=guest, s=session)
    asyncio.run(_sort(rest, settings))


async def _sort(rest: Restaurant, settings: Settings) -> None:
    db = Database(settings)
    try:
        async with db.tenant_tx(rest.tenant_id) as s:
            await sort_guests(s, rest.tenant_id, 500_000, datetime.now(UTC))
    finally:
        await db.close()
