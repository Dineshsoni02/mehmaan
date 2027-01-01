"""Guests who asked to be remembered, and who may be written to."""

from __future__ import annotations

import uuid

from sqlalchemy import Select, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import Consent, Customer, DinerSession, MenuItem, Order, OrderLine
from app.private import Vault
from app.security import CookieToken

# Raised when the wording of the two questions on the phone changes.
WORDING = 1
SERVED_STATES = ("accepted", "preparing", "ready", "served")


def phone_hash(vault: Vault, tenant_id: uuid.UUID, phone: str) -> bytes:
    """The same as for bookings, so that one request finds both."""
    return vault.fingerprint(str(tenant_id), phone)


def guest_token(vault: Vault, customer: Customer) -> CookieToken:
    """Worked out from the ID, so that a phone that missed its cookie can get it again."""
    return CookieToken(customer.tenant_id, vault.fingerprint("guest", str(customer.id)).hex())


def note_consent(db: AsyncSession, customer: Customer, purpose: str, *, granted: bool) -> None:
    db.add(
        Consent(
            tenant_id=customer.tenant_id,
            customer_id=customer.id,
            purpose=purpose,
            granted=granted,
            wording=WORDING,
            lang=customer.lang,
        )
    )


def may_be_written_to(tenant_id: uuid.UUID) -> Select[Customer]:
    """The one list of recipients. A guest is on it who said yes to messages and left a
    number, unless the same number said no on another phone. One line for each number."""
    other = aliased(Customer)
    said_no = (
        select(other.id)
        .where(
            other.tenant_id == tenant_id,
            other.phone_hash == Customer.phone_hash,
            other.messages.is_(False),
        )
        .exists()
    )
    return (
        select(Customer)
        .ext(distinct_on(Customer.phone_hash))
        .where(
            Customer.tenant_id == tenant_id,
            Customer.messages,
            Customer.phone_sealed.is_not(None),
            ~said_no,
        )
        .order_by(Customer.phone_hash, Customer.last_seen_at.desc())
    )


async def favourites(
    db: AsyncSession, tenant_id: uuid.UUID, customer_id: uuid.UUID, limit: int = 3
) -> list[tuple[MenuItem, int]]:
    """What this guest has ordered most, and how many, as long as it is on the menu."""
    count = func.sum(OrderLine.quantity)
    rows = await db.execute(
        select(MenuItem, count)
        .join(OrderLine, OrderLine.menu_item_id == MenuItem.id)
        .join(Order, Order.id == OrderLine.order_id)
        .join(DinerSession, DinerSession.id == Order.diner_session_id)
        .where(
            MenuItem.tenant_id == tenant_id,
            DinerSession.customer_id == customer_id,
            Order.state.in_(SERVED_STATES),
            ~MenuItem.archived,
        )
        .group_by(MenuItem.id)
        .order_by(count.desc(), MenuItem.id)
        .limit(limit)
    )
    return [(item, int(n)) for item, n in rows]
