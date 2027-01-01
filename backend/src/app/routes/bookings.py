"""Bookings: the public page, the guest's own link, and the staff's list.

The public part has no session. A guest gets a secret link to their booking; only a hash of
it is stored. Names and numbers never pass through the assistant.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import bookings
from app.bookings import DAYS_AHEAD, MAX_PARTY, Rules
from app.config import Settings
from app.deps import DbDep, LimiterDep, SettingsDep, StaffTx, client_ip
from app.erasure import Who, erase
from app.errors import AppError, not_found
from app.events import emit
from app.models import Booking, DiningTable, Tenant, TenantDirectory
from app.private import Vault, mask
from app.routes.staff import Strict
from app.security import CookieToken

router = APIRouter(tags=["bookings"])
Status = Literal["requested", "confirmed", "declined", "cancelled", "expired"]
Party = Annotated[int, Field(ge=1, le=MAX_PARTY, strict=True)]


def _phone(value: str) -> str:
    """Digits with an optional +, so that one number has one spelling."""
    plain = re.sub(r"[\s().-]", "", value)
    if re.fullmatch(r"[6-9]\d{9}", plain):
        plain = f"+91{plain}"
    if not re.fullmatch(r"\+[1-9]\d{7,14}", plain):
        raise ValueError("not a phone number")
    return plain


PhoneNumber = Annotated[str, StringConstraints(max_length=30), AfterValidator(_phone)]


class RulesOut(BaseModel):
    restaurant_en: str
    restaurant_hi: str
    enabled: bool
    timezone: str
    today: date  # the restaurant's, not the visitor's
    days_ahead: int
    opens_min: int
    closes_min: int
    closed_weekdays: list[int]
    max_party: int
    stay_min: int
    retain_days: int  # how long name and number are kept after the visit


def _rules_out(tenant: Tenant, settings: Settings) -> RulesOut:
    rules = Rules.of(tenant)
    return RulesOut(
        restaurant_en=tenant.name_en,
        restaurant_hi=tenant.name_hi or tenant.name_en,
        enabled=tenant.bookings_enabled,
        timezone=rules.timezone,
        today=datetime.now(rules.zone).date(),
        days_ahead=DAYS_AHEAD,
        opens_min=rules.opens_min,
        closes_min=rules.closes_min,
        closed_weekdays=list(rules.closed_weekdays),
        max_party=rules.max_party,
        stay_min=rules.stay_min,
        retain_days=settings.retain_bookings_days,
    )


async def _tenant_id(db: DbDep, slug: str) -> uuid.UUID:
    async with db.no_tenant_tx() as s:
        found = await s.scalar(
            select(TenantDirectory.tenant_id).where(TenantDirectory.slug == slug.lower())
        )
    if found is None:
        raise not_found("Restaurant")
    return found


@router.get("/api/public/{slug}/booking")
async def booking_rules(
    slug: str, request: Request, db: DbDep, settings: SettingsDep, limiter: LimiterDep
) -> RulesOut:
    limiter.check(f"book-read:{client_ip(request)}", settings.rate_booking_read_ip_per_min)
    tenant_id = await _tenant_id(db, slug)
    async with db.tenant_tx(tenant_id) as s:
        return _rules_out(await s.get_one(Tenant, tenant_id), settings)


class SlotOut(BaseModel):
    starts_at: datetime
    free: bool


class SlotsOut(BaseModel):
    timezone: str
    slots: list[SlotOut]


@router.get("/api/public/{slug}/slots")
async def booking_slots(
    slug: str,
    day: date,
    party: Annotated[int, Query(ge=1, le=MAX_PARTY)],
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    limiter: LimiterDep,
) -> SlotsOut:
    limiter.check(f"book-read:{client_ip(request)}", settings.rate_booking_read_ip_per_min)
    tenant_id = await _tenant_id(db, slug)
    async with db.tenant_tx(tenant_id) as s:
        tenant = await s.get_one(Tenant, tenant_id)
        found = []
        if tenant.bookings_enabled and abs((day - datetime.now(UTC).date()).days) <= DAYS_AHEAD + 1:
            found = await bookings.slots(s, tenant, day, party, datetime.now(UTC))
        return SlotsOut(
            timezone=tenant.timezone,
            slots=[SlotOut(starts_at=x.starts_at, free=x.free) for x in found],
        )


class BookingIn(Strict):
    starts_at: AwareDatetime
    party_size: Party
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
    phone: PhoneNumber
    lang: Literal["en", "hi"] = "en"


class BookingLink(BaseModel):
    token: str


Key = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=100)]


@router.post("/api/public/{slug}/bookings", status_code=201)
async def book(
    slug: str,
    body: BookingIn,
    key: Key,
    request: Request,
    db: DbDep,
    settings: SettingsDep,
    limiter: LimiterDep,
) -> BookingLink:
    limiter.check(f"book:{client_ip(request)}", settings.rate_booking_ip_per_min)
    vault: Vault = request.app.state.vault
    tenant_id = await _tenant_id(db, slug)
    # The link comes from the request's own key. Sent twice, it finds the same booking, and
    # neither the link nor the phone number has to be kept in `idempotency_keys`.
    token = CookieToken(tenant_id, vault.fingerprint("booking", str(tenant_id), key).hex())
    async with db.tenant_tx(tenant_id) as s:
        await bookings.request_booking(
            s,
            await s.get_one(Tenant, tenant_id),
            vault,
            **body.model_dump(),
            token_hash=token.hash,
        )
    return BookingLink(token=token.value)


# --- The guest's own link --------------------------------------------------


class OwnBooking(BaseModel):
    restaurant_en: str
    restaurant_hi: str
    timezone: str
    status: Status
    starts_at: datetime
    party_size: int
    with_table: bool  # False: a large party that staff arrange by phone


class ErasedOut(BaseModel):
    erased: bool


async def _own(s: AsyncSession, token: CookieToken) -> Booking:
    found: Booking | None = await s.scalar(
        select(Booking).where(
            Booking.tenant_id == token.tenant_id, Booking.token_hash == token.hash
        )
    )
    if found is None:
        raise not_found("Booking")
    return found


def _parse(token: str) -> CookieToken:
    parsed = CookieToken.parse(token)
    if parsed is None:
        raise not_found("Booking")
    return parsed


async def _own_out(s: AsyncSession, booking: Booking) -> OwnBooking:
    tenant = await s.get_one(Tenant, booking.tenant_id)
    return OwnBooking(
        restaurant_en=tenant.name_en,
        restaurant_hi=tenant.name_hi or tenant.name_en,
        timezone=tenant.timezone,
        status=booking.status,
        starts_at=booking.starts_at,
        party_size=booking.party_size,
        with_table=booking.dining_table_id is not None,
    )


@router.get("/api/bookings/{booking_token}")
async def own_booking(
    booking_token: str, request: Request, db: DbDep, settings: SettingsDep, limiter: LimiterDep
) -> OwnBooking:
    limiter.check(f"book-read:{client_ip(request)}", settings.rate_booking_read_ip_per_min)
    token = _parse(booking_token)
    async with db.tenant_tx(token.tenant_id) as s:
        return await _own_out(s, await _own(s, token))


@router.post("/api/bookings/{booking_token}/cancel")
async def cancel_own(
    booking_token: str, request: Request, db: DbDep, settings: SettingsDep, limiter: LimiterDep
) -> OwnBooking:
    """Repeating it changes nothing, so it needs no idempotency key."""
    limiter.check(f"book:{client_ip(request)}", settings.rate_booking_ip_per_min)
    token = _parse(booking_token)
    async with db.tenant_tx(token.tenant_id) as s:
        booking = await _own(s, token)
        if booking.starts_at <= datetime.now(UTC):
            raise AppError(409, "booking_moved_on", "This booking has begun.")
        booking = await bookings.change(s, booking, "cancelled", actor="guest", actor_id=None)
        return await _own_out(s, booking)


@router.delete("/api/bookings/{booking_token}")
async def erase_own(
    booking_token: str, request: Request, db: DbDep, settings: SettingsDep, limiter: LimiterDep
) -> ErasedOut:
    """Name, number and the booking itself. A table that was still held is free again."""
    limiter.check(f"book:{client_ip(request)}", settings.rate_booking_ip_per_min)
    token = _parse(booking_token)
    async with db.tenant_tx(token.tenant_id) as s:
        booking = await _own(s, token)
        await erase(s, token.tenant_id, Who(bookings=[booking.id]))
        bookings.audit(s, booking, "erased", "guest", None)
        await emit(s, token.tenant_id, "booking")
    return ErasedOut(erased=True)


# --- Staff -----------------------------------------------------------------


class StaffBooking(BaseModel):
    id: uuid.UUID
    status: Status
    starts_at: datetime
    ends_at: datetime
    party_size: int
    table: str | None
    name: str
    phone_masked: str
    created_at: datetime


def _vault(request: Request) -> Vault:
    vault: Vault = request.app.state.vault
    return vault


async def _staff_out(tx: StaffTx, vault: Vault, rows: list[Booking]) -> list[StaffBooking]:
    labels = {
        row.id: row.label
        for row in await tx.db.execute(
            select(DiningTable.id, DiningTable.label).where(
                DiningTable.tenant_id == tx.tenant_id,
                DiningTable.id.in_({b.dining_table_id for b in rows}),
            )
        )
    }
    return [
        StaffBooking(
            id=b.id,
            status=b.status,
            starts_at=b.starts_at,
            ends_at=b.ends_at,
            party_size=b.party_size,
            table=labels.get(b.dining_table_id) if b.dining_table_id else None,
            name=vault.open(b.name_sealed),
            phone_masked=mask(vault.open(b.phone_sealed)),
            created_at=b.created_at,
        )
        for b in rows
    ]


class BookingsOut(BaseModel):
    timezone: str
    bookings: list[StaffBooking]


@router.get("/api/staff/bookings")
async def staff_bookings(tx: StaffTx, request: Request) -> BookingsOut:
    """Everything from the last few hours on, in order of time."""
    tenant = await tx.db.get_one(Tenant, tx.tenant_id)
    rows = await tx.db.scalars(
        select(Booking)
        .where(
            Booking.tenant_id == tx.tenant_id,
            Booking.ends_at > datetime.now(UTC) - timedelta(hours=3),
        )
        .order_by(Booking.starts_at, Booking.created_at)
        .limit(300)
    )
    return BookingsOut(
        timezone=tenant.timezone, bookings=await _staff_out(tx, _vault(request), list(rows))
    )


class DecideBooking(Strict):
    status: Literal["confirmed", "declined", "cancelled"]


@router.post("/api/staff/bookings/{booking_id}/decide")
async def decide_booking(booking_id: uuid.UUID, body: DecideBooking, tx: StaffTx) -> JSONResponse:
    booking = await bookings.find_booking(tx.db, tx.tenant_id, booking_id)
    await bookings.change(tx.db, booking, body.status, actor="staff", actor_id=tx.user.id)
    # Without name and number: this answer is kept in `idempotency_keys` for two days.
    return await tx.reply({"status": body.status})


class PhoneOut(BaseModel):
    phone: str


@router.get("/api/staff/bookings/{booking_id}/phone")
async def show_phone(booking_id: uuid.UUID, tx: StaffTx, request: Request) -> PhoneOut:
    """The whole number, for a call. Who looked is written down."""
    booking = await bookings.find_booking(tx.db, tx.tenant_id, booking_id)
    tx.audit("booking.phone_shown", "booking", booking.id)
    return PhoneOut(phone=_vault(request).open(booking.phone_sealed))


class RulesIn(Strict):
    enabled: bool
    opens_min: int = Field(ge=0, lt=24 * 60, strict=True)
    closes_min: int = Field(gt=0, le=30 * 60, strict=True)  # at most 6 in the morning
    closed_weekdays: list[Annotated[int, Field(ge=1, le=7)]] = Field(max_length=6)
    max_party: Party
    stay_min: int = Field(ge=30, le=360, strict=True)


@router.get("/api/staff/booking-rules")
async def read_rules(tx: StaffTx, settings: SettingsDep) -> RulesOut:
    return _rules_out(await tx.db.get_one(Tenant, tx.tenant_id), settings)


@router.put("/api/staff/booking-rules")
async def write_rules(body: RulesIn, tx: StaffTx, settings: SettingsDep) -> JSONResponse:
    tx.require_owner()
    if body.opens_min + body.stay_min > body.closes_min:
        raise AppError(422, "booking_hours", "Closing time leaves no room for a booking.")
    tenant = await tx.db.get_one(Tenant, tx.tenant_id)
    tenant.bookings_enabled = body.enabled
    tenant.booking_opens_min = body.opens_min
    tenant.booking_closes_min = body.closes_min
    tenant.booking_closed_weekdays = sorted(set(body.closed_weekdays))
    tenant.booking_max_party = body.max_party
    tenant.booking_stay_min = body.stay_min
    tx.audit("booking_rules.updated", "tenant", tx.tenant_id, **body.model_dump())
    await tx.db.flush()
    return await tx.reply(_rules_out(tenant, settings))
