"""What a guest decides about their own data, from the phone that is at the table.

Being remembered is a choice. Until somebody makes it, no row about a guest exists, and a
diet, a name or a number is refused.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StringConstraints, model_validator
from sqlalchemy import select, update

from app.config import Settings
from app.customers import WORDING, favourites, guest_token, note_consent, phone_hash
from app.deps import DinerTx, SettingsDep
from app.erasure import Who, erase
from app.models import Customer, DinerSession
from app.private import Vault, mask
from app.routes.bookings import PhoneNumber
from app.routes.staff import Strict

router = APIRouter(prefix="/api/diner/me", tags=["guest"])


def guest_cookie(tenant_id: uuid.UUID) -> str:
    """One for each restaurant, because a phone may visit several that use this app."""
    return f"mh_guest_{tenant_id.hex[:12]}"


class MeOut(BaseModel):
    remembered: bool
    wording: int  # the version of the two questions that this answer belongs to
    retain_days: int
    chat_days: int
    name: str | None = None
    phone_masked: str | None = None
    messages: bool = False
    diet: Literal["veg"] | None = None
    usual: list[uuid.UUID] = []


def _vault(request: Request) -> Vault:
    vault: Vault = request.app.state.vault
    return vault


async def _mine(tx: DinerTx, *, lock: bool = False) -> Customer | None:
    if tx.session.customer_id is None:
        return None
    query = select(Customer).where(
        Customer.tenant_id == tx.tenant_id, Customer.id == tx.session.customer_id
    )
    found: Customer | None = await tx.db.scalar(query.with_for_update() if lock else query)
    return found


def _set_cookie(response: Response, vault: Vault, guest: Customer, settings: Settings) -> None:
    response.set_cookie(
        guest_cookie(guest.tenant_id),
        guest_token(vault, guest).value,
        max_age=settings.retain_customers_days * 24 * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.get("")
async def me(tx: DinerTx, request: Request, response: Response, settings: SettingsDep) -> MeOut:
    limits = {
        "wording": WORDING,
        "retain_days": settings.retain_customers_days,
        "chat_days": settings.retain_chat_days,
    }
    guest = await _mine(tx)
    if guest is None:
        return MeOut(remembered=False, **limits)
    vault = _vault(request)
    # Here too, so that a phone that lost the answer to its "yes" is still known next time.
    _set_cookie(response, vault, guest, settings)
    return MeOut(
        remembered=True,
        name=vault.open(guest.name_sealed) if guest.name_sealed else None,
        phone_masked=mask(vault.open(guest.phone_sealed)) if guest.phone_sealed else None,
        messages=guest.messages,
        diet=guest.diet,
        usual=[item.id for item, _ in await favourites(tx.db, tx.tenant_id, guest.id)],
        **limits,
    )


class MeIn(Strict):
    # The yes itself. There is no way to send a name without it.
    remember: Literal[True]
    messages: bool
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    # Leave out to keep the number that is stored.
    phone: PhoneNumber | None = None
    diet: Literal["veg"] | None = None
    lang: Literal["en", "hi"] = "en"

    @model_validator(mode="after")
    def _number_only_for_messages(self) -> MeIn:
        if self.phone and not self.messages:
            raise ValueError("a number is only taken from guests who want messages")
        return self


@router.put("")
async def remember(
    body: MeIn, tx: DinerTx, request: Request, settings: SettingsDep
) -> JSONResponse:
    vault = _vault(request)
    guest = await _mine(tx, lock=True)
    new = guest is None
    if guest is None:
        guest = Customer(id=uuid.uuid4(), tenant_id=tx.tenant_id, messages=False, lang=body.lang)
        guest.token_hash = guest_token(vault, guest).hash
        tx.db.add(guest)
        await tx.db.flush()
        await tx.db.execute(
            update(DinerSession)
            .where(DinerSession.tenant_id == tx.tenant_id, DinerSession.id == tx.session.id)
            .values(customer_id=guest.id)
        )
        note_consent(tx.db, guest, "remember", granted=True)
    guest.lang, guest.diet = body.lang, body.diet
    guest.last_seen_at = datetime.now(UTC)
    guest.name_sealed = vault.seal(body.name) if body.name else None
    if body.phone:
        guest.phone_sealed = vault.seal(body.phone)
        guest.phone_hash = phone_hash(vault, tx.tenant_id, body.phone)
    wants = body.messages and guest.phone_sealed is not None
    if wants != guest.messages or (new and wants):
        note_consent(tx.db, guest, "messages", granted=wants)
    guest.messages = wants
    if not wants:
        guest.phone_sealed = None  # held for messages only
    tx.audit("customer.remembered" if new else "customer.updated", "customer", guest.id)
    # Without name and number: this answer is kept in `idempotency_keys` for two days.
    response = await tx.reply({"remembered": True, "messages": wants})
    _set_cookie(response, vault, guest, settings)
    return response


@router.delete("")
async def forget_me(tx: DinerTx) -> JSONResponse:
    """Everything this phone has left here, also if it never asked to be remembered."""
    guest = await _mine(tx, lock=True)
    await erase(
        tx.db,
        tx.tenant_id,
        Who(customers=[guest.id] if guest else [], sessions=[tx.session.id]),
        keep_key=tx.idempotency_key,
    )
    tx.audit("customer.erased", "customer", guest.id if guest else None, by="guest")
    response = await tx.reply({"erased": True})
    response.delete_cookie(guest_cookie(tx.tenant_id), path="/")
    return response
