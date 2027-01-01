"""Booking a table from the public link.

Times are stored in UTC. Opening hours belong to a day of service in the restaurant's own
time zone: a place that is open from 12:00 to 25:00 takes guests until 1 in the morning, and
00:30 on Saturday is still Friday's service.

Two bookings can never hold one table at the same time. The database refuses the second one
(`no_double_booking`), so it does not matter how many requests arrive at once.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from psycopg.errors import ExclusionViolation
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import AppError, not_found
from app.events import emit
from app.models import AuditLog, Booking, DiningTable, Tenant
from app.private import Vault

LEAD = timedelta(minutes=30)
DAYS_AHEAD = 30
STEP_MIN = 30
MAX_PARTY = 50
MAX_OPEN_PER_PHONE = 3
HOLDS = ("requested", "confirmed")
Refusal = Literal["past", "too_far", "closed"]


@dataclass(frozen=True)
class Rules:
    """Minutes since midnight of the day of service; `closes` may be more than 24 hours."""

    timezone: str
    opens_min: int
    closes_min: int
    closed_weekdays: tuple[int, ...]  # 1 is Monday
    max_party: int
    stay_min: int

    @classmethod
    def of(cls, tenant: Tenant) -> Rules:
        return cls(
            tenant.timezone,
            tenant.booking_opens_min,
            tenant.booking_closes_min,
            tuple(tenant.booking_closed_weekdays),
            tenant.booking_max_party,
            tenant.booking_stay_min,
        )

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def stay(self) -> timedelta:
        return timedelta(minutes=self.stay_min)


def at(rules: Rules, day: date, minute: int) -> datetime:
    """The moment, in UTC, when the restaurant's clocks show this minute of a day of service."""
    local = datetime(day.year, day.month, day.day) + timedelta(minutes=minute)
    return local.replace(tzinfo=rules.zone).astimezone(UTC)


def check_time(rules: Rules, starts_at: datetime, now: datetime) -> Refusal | None:
    if starts_at < now + LEAD:
        return "past"
    if starts_at > now + timedelta(days=DAYS_AHEAD):
        return "too_far"
    local = starts_at.astimezone(rules.zone)
    minute = local.hour * 60 + local.minute
    for day, since in (
        (local.date(), minute),
        (local.date() - timedelta(days=1), minute + 24 * 60),
    ):
        if (
            day.isoweekday() not in rules.closed_weekdays
            and rules.opens_min <= since <= rules.closes_min - rules.stay_min
        ):
            return None
    return "closed"


def needs_staff(rules: Rules, party_size: int) -> bool:
    """Too many for one table: staff arrange it themselves, so no table is held."""
    return party_size > rules.max_party


@dataclass(frozen=True)
class Slot:
    starts_at: datetime
    free: bool


async def _tables(db: AsyncSession, tenant_id: uuid.UUID, party_size: int) -> list[DiningTable]:
    """Every table that is large enough, the smallest first."""
    rows = await db.scalars(
        select(DiningTable)
        .where(
            DiningTable.tenant_id == tenant_id,
            DiningTable.active,
            DiningTable.seats >= party_size,
        )
        .order_by(DiningTable.seats, DiningTable.label)
    )
    return list(rows)


async def slots(
    db: AsyncSession, tenant: Tenant, day: date, party_size: int, now: datetime
) -> list[Slot]:
    rules = Rules.of(tenant)
    times = [
        at(rules, day, minute)
        for minute in range(rules.opens_min, rules.closes_min - rules.stay_min + 1, STEP_MIN)
    ]
    times = [t for t in times if check_time(rules, t, now) is None]
    if not times or needs_staff(rules, party_size):
        return [Slot(t, True) for t in times]
    tables = {t.id for t in await _tables(db, tenant.id, party_size)}
    taken = (
        await db.execute(
            select(Booking.dining_table_id, Booking.starts_at, Booking.ends_at).where(
                Booking.tenant_id == tenant.id,
                Booking.status.in_(HOLDS),
                Booking.dining_table_id.in_(tables),
                Booking.starts_at < times[-1] + rules.stay,
                Booking.ends_at > times[0],
            )
        )
    ).all()
    return [
        Slot(t, bool(tables - {b[0] for b in taken if b[1] < t + rules.stay and b[2] > t}))
        for t in times
    ]


async def request_booking(
    db: AsyncSession,
    tenant: Tenant,
    vault: Vault,
    *,
    starts_at: datetime,
    party_size: int,
    name: str,
    phone: str,
    lang: str,
    token_hash: bytes,
) -> Booking:
    """Ask for a table. It is held from now on, and staff confirm or decline."""
    known: Booking | None = await db.scalar(
        select(Booking).where(Booking.tenant_id == tenant.id, Booking.token_hash == token_hash)
    )
    if known:
        return known  # the same form sent twice
    now = datetime.now(UTC)
    rules = Rules.of(tenant)
    if not tenant.bookings_enabled:
        raise AppError(409, "bookings_off", "This restaurant takes no bookings here.")
    if why := check_time(rules, starts_at, now):
        raise AppError(422, f"booking_{why}", "The restaurant takes no bookings for this time.")
    phone_hash = vault.fingerprint(str(tenant.id), phone)
    # One after the other per restaurant. Several at once could pass the limit per phone
    # together, and while looking for a free table they would wait for each other in a circle.
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(tenant.id), 0))))
    open_ones = await db.scalar(
        select(func.count())
        .select_from(Booking)
        .where(
            Booking.tenant_id == tenant.id,
            Booking.phone_hash == phone_hash,
            Booking.status.in_(HOLDS),
            Booking.ends_at > now,
        )
    )
    if (open_ones or 0) >= MAX_OPEN_PER_PHONE:
        raise AppError(409, "booking_many", "There are several bookings already. Please call.")

    row = {
        "tenant_id": tenant.id,
        "party_size": party_size,
        "starts_at": starts_at,
        "ends_at": starts_at + rules.stay,
        "name_sealed": vault.seal(name),
        "phone_sealed": vault.seal(phone),
        "phone_hash": phone_hash,
        "token_hash": token_hash,
        "lang": lang,
    }
    if needs_staff(rules, party_size):
        booking = Booking(id=uuid.uuid4(), **row)
        db.add(booking)
        await db.flush()
    else:
        booking = await _hold_a_table(db, tenant.id, party_size, row)
    _audit(db, booking, "requested", "guest", None)
    await emit(db, tenant.id, "booking")
    return booking


async def _hold_a_table(
    db: AsyncSession, tenant_id: uuid.UUID, party_size: int, row: dict[str, object]
) -> Booking:
    for table in await _tables(db, tenant_id, party_size):
        booking = Booking(id=uuid.uuid4(), dining_table_id=table.id, **row)
        try:
            async with db.begin_nested():
                db.add(booking)
        except IntegrityError as exc:
            if not isinstance(exc.orig, ExclusionViolation):
                raise
            continue  # taken, perhaps a moment ago: try the next table
        return booking
    raise AppError(409, "booking_full", "No table is free at that time.")


def _audit(
    db: AsyncSession, booking: Booking, what: str, actor: str, actor_id: uuid.UUID | None
) -> None:
    # No name and no number: the audit log outlives the booking.
    db.add(
        AuditLog(
            tenant_id=booking.tenant_id,
            actor_type=actor,
            actor_id=actor_id,
            action=f"booking.{what}",
            subject_type="booking",
            subject_id=booking.id,
            detail={"party_size": booking.party_size, "starts_at": booking.starts_at.isoformat()},
        )
    )


STEPS: dict[str, tuple[str, ...]] = {
    "confirmed": ("requested",),
    "declined": ("requested",),
    "cancelled": ("requested", "confirmed"),
}


async def change(
    db: AsyncSession,
    booking: Booking,
    status: Literal["confirmed", "declined", "cancelled"],
    *,
    actor: Literal["staff", "guest"],
    actor_id: uuid.UUID | None,
) -> Booking:
    """Compare-and-set, like every decision here. Repeating it changes nothing."""
    done: Booking | None = await db.scalar(
        update(Booking)
        .where(
            Booking.tenant_id == booking.tenant_id,
            Booking.id == booking.id,
            Booking.status.in_(STEPS[status]),
        )
        .values(status=status, decided_at=datetime.now(UTC), decided_by=actor_id)
        .returning(Booking)
        .execution_options(populate_existing=True)
    )
    if done is None:
        await db.refresh(booking)
        if booking.status == status:
            return booking
        raise AppError(409, "booking_moved_on", "This booking has changed.", now=booking.status)
    _audit(db, done, status, actor, actor_id)
    await emit(db, booking.tenant_id, "booking")
    return done


async def find_booking(db: AsyncSession, tenant_id: uuid.UUID, booking_id: uuid.UUID) -> Booking:
    found: Booking | None = await db.scalar(
        select(Booking).where(Booking.tenant_id == tenant_id, Booking.id == booking_id)
    )
    if found is None:
        raise not_found("Booking")
    return found
