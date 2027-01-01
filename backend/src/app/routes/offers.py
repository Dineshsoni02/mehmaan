"""What the owner sets around the menu: offers, house information, the assistant's switch."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import delete, func, insert, select, update

from app import offers
from app.ai.guard import Guard
from app.deps import DinerTx, SettingsDep, StaffCtx, StaffTx
from app.errors import not_found
from app.events import emit
from app.models import AiSpend, MenuCategory, Offer, Policy, Tenant
from app.orders import set_offer
from app.routes.staff import MAX_PRICE_PAISE, Name, Strict

router = APIRouter(tags=["offers"])

Paise = Annotated[int, Field(gt=0, le=MAX_PRICE_PAISE, strict=True)]


class OfferIn(Strict):
    name_en: Name
    name_hi: Name
    percent_bp: int | None = Field(default=None, ge=1, le=10_000, strict=True)
    amount_paise: Paise | None = None
    max_discount_paise: Paise | None = None
    min_subtotal_paise: int = Field(default=0, ge=0, le=MAX_PRICE_PAISE, strict=True)
    category_id: uuid.UUID | None = None
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    active: bool = True

    @model_validator(mode="after")
    def _makes_sense(self) -> OfferIn:
        if (self.percent_bp is None) == (self.amount_paise is None):
            raise ValueError("give either a percentage or an amount")
        if self.ends_at <= self.starts_at:
            raise ValueError("an offer must end after it starts")
        return self


class OfferOut(OfferIn):
    id: uuid.UUID


def _out(offer: Offer) -> OfferOut:
    return OfferOut.model_validate({name: getattr(offer, name) for name in OfferOut.model_fields})


async def _check_category(tx: StaffCtx, category_id: uuid.UUID | None) -> None:
    if category_id and not await tx.db.scalar(
        select(MenuCategory.id).where(
            MenuCategory.tenant_id == tx.tenant_id, MenuCategory.id == category_id
        )
    ):
        raise not_found("Category")


@router.get("/api/staff/offers")
async def list_offers(tx: StaffTx) -> list[OfferOut]:
    rows = await tx.db.scalars(
        select(Offer)
        .where(Offer.tenant_id == tx.tenant_id)
        .order_by(Offer.ends_at.desc(), Offer.id)
        .limit(200)
    )
    return [_out(o) for o in rows]


@router.post("/api/staff/offers", status_code=201)
async def create_offer(body: OfferIn, tx: StaffTx) -> JSONResponse:
    tx.require_owner()
    await _check_category(tx, body.category_id)
    offer = Offer(id=uuid.uuid4(), tenant_id=tx.tenant_id, **body.model_dump())
    tx.db.add(offer)
    await tx.db.flush()
    tx.audit("offer.created", "offer", offer.id, **body.model_dump(mode="json"))
    await emit(tx.db, tx.tenant_id, "menu")
    return await tx.reply(_out(offer), 201)


@router.put("/api/staff/offers/{offer_id}")
async def update_offer(offer_id: uuid.UUID, body: OfferIn, tx: StaffTx) -> JSONResponse:
    tx.require_owner()
    await _check_category(tx, body.category_id)
    offer = await tx.db.scalar(
        select(Offer).where(Offer.tenant_id == tx.tenant_id, Offer.id == offer_id).with_for_update()
    )
    if offer is None:
        raise not_found("Offer")
    for name, value in body.model_dump().items():
        setattr(offer, name, value)
    tx.audit("offer.updated", "offer", offer.id, **body.model_dump(mode="json"))
    await emit(tx.db, tx.tenant_id, "menu")
    return await tx.reply(_out(offer))


# --- On the diner's phone --------------------------------------------------


class DinerOffer(BaseModel):
    id: uuid.UUID
    name_en: str
    name_hi: str
    percent_bp: int | None
    amount_paise: int | None
    max_discount_paise: int | None
    min_subtotal_paise: int
    category_en: str | None
    category_hi: str | None


@router.get("/api/diner/offers")
async def diner_offers(tx: DinerTx) -> list[DinerOffer]:
    rows = await offers.running(tx.db, tx.tenant_id)
    categories = {
        c.id: c
        for c in await tx.db.scalars(
            select(MenuCategory).where(
                MenuCategory.tenant_id == tx.tenant_id,
                MenuCategory.id.in_({o.category_id for o in rows if o.category_id}),
            )
        )
    }
    out = []
    for o in rows:
        category = categories.get(o.category_id) if o.category_id else None
        out.append(
            DinerOffer(
                id=o.id,
                name_en=o.name_en,
                name_hi=o.name_hi,
                percent_bp=o.percent_bp,
                amount_paise=o.amount_paise,
                max_discount_paise=o.max_discount_paise,
                min_subtotal_paise=o.min_subtotal_paise,
                category_en=category.name_en if category else None,
                category_hi=category.name_hi if category else None,
            )
        )
    return out


class CartOfferIn(Strict):
    offer_id: uuid.UUID | None


@router.put("/api/diner/cart/offer")
async def put_offer(body: CartOfferIn, tx: DinerTx) -> JSONResponse:
    return await tx.reply(await set_offer(tx.db, tx.tenant_id, tx.session.id, body.offer_id))


# --- House information -----------------------------------------------------

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]


class PolicyBody(Strict):
    title_en: Name
    title_hi: Name
    body_en: Text
    body_hi: Text


class PoliciesBody(Strict):
    """The whole list in order, so there is one thing to save and no half-saved state."""

    policies: list[PolicyBody] = Field(max_length=20)


@router.get("/api/staff/policies")
async def read_policies(tx: StaffTx) -> PoliciesBody:
    rows = await tx.db.scalars(
        select(Policy).where(Policy.tenant_id == tx.tenant_id).order_by(Policy.position, Policy.id)
    )
    return PoliciesBody(
        policies=[
            PolicyBody(
                title_en=p.title_en, title_hi=p.title_hi, body_en=p.body_en, body_hi=p.body_hi
            )
            for p in rows
        ]
    )


@router.put("/api/staff/policies")
async def write_policies(body: PoliciesBody, tx: StaffTx) -> JSONResponse:
    tx.require_owner()
    await tx.db.execute(delete(Policy).where(Policy.tenant_id == tx.tenant_id))
    if body.policies:
        await tx.db.execute(
            insert(Policy),
            [
                {"tenant_id": tx.tenant_id, "position": n, **p.model_dump()}
                for n, p in enumerate(body.policies)
            ],
        )
    tx.audit("policies.updated", "tenant", tx.tenant_id, count=len(body.policies))
    return await tx.reply(body)


# --- The assistant ---------------------------------------------------------


class AssistantOut(BaseModel):
    enabled: bool  # the owner's switch
    status: Literal["on", "off", "unavailable"]  # what a guest gets right now
    configured: bool  # the operator has given it a model to talk to
    spent_today_usd_cents: float
    cap_usd_cents: int


class AssistantIn(Strict):
    enabled: bool


async def _assistant(tx: StaffCtx, request: Request, cap: int, enabled: bool) -> AssistantOut:
    guard: Guard = request.app.state.guard
    spent = await tx.db.scalar(
        select(func.coalesce(func.sum(AiSpend.spent_nano_usd + AiSpend.held_nano_usd), 0)).where(
            AiSpend.tenant_id == tx.tenant_id, AiSpend.day == datetime.now(UTC).date()
        )
    )
    return AssistantOut(
        enabled=enabled,
        status=guard.state(enabled=enabled, used_nano_usd=int(spent or 0)),
        configured=guard.configured,
        spent_today_usd_cents=round(int(spent or 0) / 10_000_000, 2),
        cap_usd_cents=cap,
    )


@router.get("/api/staff/assistant")
async def read_assistant(tx: StaffTx, request: Request, settings: SettingsDep) -> AssistantOut:
    tenant = await tx.db.get_one(Tenant, tx.tenant_id)
    return await _assistant(tx, request, settings.ai_daily_cap_cents, tenant.ai_enabled)


@router.put("/api/staff/assistant")
async def switch_assistant(
    body: AssistantIn, tx: StaffTx, request: Request, settings: SettingsDep
) -> JSONResponse:
    """Works at once: open chats are told, and a running answer may not make another call."""
    tx.require_owner()
    await tx.db.execute(
        update(Tenant).where(Tenant.id == tx.tenant_id).values(ai_enabled=body.enabled)
    )
    tx.audit("assistant.switched", "tenant", tx.tenant_id, enabled=body.enabled)
    await emit(tx.db, tx.tenant_id, "assistant")
    return await tx.reply(await _assistant(tx, request, settings.ai_daily_cap_cents, body.enabled))
