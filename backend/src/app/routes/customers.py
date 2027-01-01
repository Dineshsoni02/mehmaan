"""The owner's view of guests who asked to be remembered: groups, drafts and recipients.

Owner only. Lists show four digits of a number. Whole numbers leave in one way: the file of
guests who said yes to messages, and that is written to the audit log.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, select

from app.ai.guard import Guard, Unavailable
from app.customers import favourites, may_be_written_to, phone_hash
from app.deps import StaffCtx, StaffTx
from app.drafts import MAX_BODY, BadDraftError, from_assistant, from_template
from app.erasure import Who, erase, with_number
from app.errors import AppError, not_found
from app.models import Consent, Customer, MessageDraft, Offer, Tenant
from app.private import Vault, mask
from app.routes.bookings import PhoneNumber
from app.routes.staff import Strict
from app.segments import SEGMENTS, Segment

router = APIRouter(prefix="/api/staff", tags=["customers"])


def _vault(request: Request) -> Vault:
    vault: Vault = request.app.state.vault
    return vault


class CustomerOut(BaseModel):
    id: uuid.UUID
    name: str | None
    phone_masked: str | None
    messages: bool
    segments: list[Segment]
    visits: int
    spent_paise: int  # within the time that "high value" looks at
    last_visit_at: datetime | None
    since: datetime


def _out(vault: Vault, c: Customer) -> CustomerOut:
    return CustomerOut(
        id=c.id,
        name=vault.open(c.name_sealed) if c.name_sealed else None,
        phone_masked=mask(vault.open(c.phone_sealed)) if c.phone_sealed else None,
        messages=c.messages,
        segments=c.segments,
        visits=c.visits,
        spent_paise=c.spent_paise,
        last_visit_at=c.last_visit_at,
        since=c.created_at,
    )


class SegmentOut(BaseModel):
    segment: Segment
    guests: int
    recipients: int


class CustomersOut(BaseModel):
    total: int
    segments: list[SegmentOut]
    customers: list[CustomerOut]


@router.get("/customers")
async def list_customers(
    tx: StaffTx, request: Request, segment: Segment | None = None
) -> CustomersOut:
    tx.require_owner()
    mine = Customer.tenant_id == tx.tenant_id
    recipients = may_be_written_to(tx.tenant_id).subquery()
    counts = []
    for name in SEGMENTS:
        guests = await tx.db.scalar(
            select(func.count())
            .select_from(Customer)
            .where(mine, Customer.segments.contains([name]))
        )
        reach = await tx.db.scalar(
            select(func.count())
            .select_from(recipients)
            .where(recipients.c.segments.contains([name]))
        )
        counts.append(SegmentOut(segment=name, guests=guests or 0, recipients=reach or 0))
    query = select(Customer).where(mine)
    if segment:
        query = query.where(Customer.segments.contains([segment]))
    rows = await tx.db.scalars(
        query.order_by(Customer.last_visit_at.desc().nulls_last(), Customer.id).limit(200)
    )
    return CustomersOut(
        total=await tx.db.scalar(select(func.count()).select_from(Customer).where(mine)) or 0,
        segments=counts,
        customers=[_out(_vault(request), c) for c in rows],
    )


class ConsentOut(BaseModel):
    at: datetime
    purpose: Literal["remember", "messages"]
    granted: bool


class DishCount(BaseModel):
    name_en: str
    name_hi: str
    quantity: int


class CustomerDetail(CustomerOut):
    diet: Literal["veg"] | None
    notes: str
    favourites: list[DishCount]
    consents: list[ConsentOut]


async def _find(tx: StaffCtx, customer_id: uuid.UUID) -> Customer:
    found: Customer | None = await tx.db.scalar(
        select(Customer).where(Customer.tenant_id == tx.tenant_id, Customer.id == customer_id)
    )
    if found is None:
        raise not_found("Guest")
    return found


@router.get("/customers/{customer_id}")
async def one_customer(customer_id: uuid.UUID, tx: StaffTx, request: Request) -> CustomerDetail:
    tx.require_owner()
    guest = await _find(tx, customer_id)
    vault = _vault(request)
    consents = await tx.db.scalars(
        select(Consent)
        .where(Consent.tenant_id == tx.tenant_id, Consent.customer_id == guest.id)
        .order_by(Consent.at.desc())
        .limit(50)
    )
    return CustomerDetail(
        **_out(vault, guest).model_dump(),
        diet=guest.diet,
        notes=vault.open(guest.notes_sealed) if guest.notes_sealed else "",
        favourites=[
            DishCount(name_en=i.name_en, name_hi=i.name_hi, quantity=n)
            for i, n in await favourites(tx.db, tx.tenant_id, guest.id, 5)
        ],
        consents=[ConsentOut(at=c.at, purpose=c.purpose, granted=c.granted) for c in consents],
    )


class NotesIn(Strict):
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


@router.put("/customers/{customer_id}/notes")
async def write_notes(
    customer_id: uuid.UUID, body: NotesIn, tx: StaffTx, request: Request
) -> JSONResponse:
    tx.require_owner()
    guest = await _find(tx, customer_id)
    guest.notes_sealed = _vault(request).seal(body.notes) if body.notes else None
    tx.audit("customer.notes_changed", "customer", guest.id)
    return await tx.reply({"saved": True})


async def _erase(tx: StaffCtx, who: Who) -> JSONResponse:
    await erase(tx.db, tx.tenant_id, who)
    for customer_id in who.customers:
        tx.audit("customer.erased", "customer", customer_id, by="owner")
    for booking_id in who.bookings:
        tx.audit("booking.erased", "booking", booking_id, by="owner")
    return await tx.reply({"guests": len(who.customers), "bookings": len(who.bookings)})


@router.delete("/customers/{customer_id}")
async def erase_customer(customer_id: uuid.UUID, tx: StaffTx) -> JSONResponse:
    """This guest, and whatever else was left under the same number."""
    tx.require_owner()
    guest = await _find(tx, customer_id)
    who = Who(customers=[guest.id])
    if guest.phone_hash:
        same = await with_number(tx.db, tx.tenant_id, guest.phone_hash)
        who = Who(customers=sorted({guest.id, *same.customers}), bookings=same.bookings)
    return await _erase(tx, who)


class NumberIn(Strict):
    phone: PhoneNumber


@router.post("/erase-number")
async def erase_number(body: NumberIn, tx: StaffTx, request: Request) -> JSONResponse:
    """For a guest who asks by phone or in person, also if they only booked a table."""
    tx.require_owner()
    wanted = phone_hash(_vault(request), tx.tenant_id, body.phone)
    return await _erase(tx, await with_number(tx.db, tx.tenant_id, wanted))


# --- Drafts ----------------------------------------------------------------

Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_BODY)]


class DraftIn(Strict):
    segment: Segment
    offer_id: uuid.UUID | None = None
    source: Literal["template", "assistant"] = "template"


class DraftEdit(Strict):
    body_en: Body
    body_hi: Body


class DraftOut(BaseModel):
    id: uuid.UUID
    segment: Segment
    body_en: str
    body_hi: str
    source: Literal["template", "assistant"]
    created_at: datetime
    updated_at: datetime


def _draft_out(draft: MessageDraft) -> DraftOut:
    return DraftOut.model_validate({n: getattr(draft, n) for n in DraftOut.model_fields})


async def _draft(tx: StaffCtx, draft_id: uuid.UUID) -> MessageDraft:
    found: MessageDraft | None = await tx.db.scalar(
        select(MessageDraft).where(
            MessageDraft.tenant_id == tx.tenant_id, MessageDraft.id == draft_id
        )
    )
    if found is None:
        raise not_found("Draft")
    return found


@router.get("/drafts")
async def list_drafts(tx: StaffTx) -> list[DraftOut]:
    tx.require_owner()
    rows = await tx.db.scalars(
        select(MessageDraft)
        .where(MessageDraft.tenant_id == tx.tenant_id)
        .order_by(MessageDraft.created_at.desc(), MessageDraft.id)
        .limit(50)
    )
    return [_draft_out(d) for d in rows]


@router.post("/drafts", status_code=201)
async def create_draft(body: DraftIn, tx: StaffTx, request: Request) -> JSONResponse:
    tx.require_owner()
    offer = None
    if body.offer_id:
        offer = await tx.db.scalar(
            select(Offer).where(Offer.tenant_id == tx.tenant_id, Offer.id == body.offer_id)
        )
        if offer is None:
            raise not_found("Offer")
        if not offer.active or offer.ends_at <= datetime.now(UTC):
            raise AppError(409, "offer_over", "This offer is over or switched off.")
    tenant = await tx.db.get_one(Tenant, tx.tenant_id)
    if body.source == "assistant":
        guard: Guard = request.app.state.guard
        try:
            words = await from_assistant(guard, tx.tenant_id, tenant, body.segment, offer)
        except Unavailable as exc:
            raise AppError(
                503, "assistant_unavailable", "The assistant is not available now."
            ) from exc
        except BadDraftError as exc:
            raise AppError(502, "draft_failed", "The assistant wrote nothing usable.") from exc
    else:
        words = from_template(tenant, body.segment, offer)
    now = datetime.now(UTC)
    draft = MessageDraft(
        id=uuid.uuid4(),
        tenant_id=tx.tenant_id,
        segment=body.segment,
        offer_id=body.offer_id,
        body_en=words[0],
        body_hi=words[1],
        source=body.source,
        created_at=now,
        updated_at=now,
    )
    tx.db.add(draft)
    tx.audit("draft.created", "draft", draft.id, source=body.source)
    return await tx.reply(_draft_out(draft), 201)


@router.put("/drafts/{draft_id}")
async def edit_draft(draft_id: uuid.UUID, body: DraftEdit, tx: StaffTx) -> JSONResponse:
    tx.require_owner()
    draft = await _draft(tx, draft_id)
    draft.body_en, draft.body_hi = body.body_en, body.body_hi
    draft.updated_at = datetime.now(UTC)
    tx.audit("draft.updated", "draft", draft.id)
    return await tx.reply(_draft_out(draft))


@router.delete("/drafts/{draft_id}")
async def delete_draft(draft_id: uuid.UUID, tx: StaffTx) -> JSONResponse:
    tx.require_owner()
    await tx.db.delete(await _draft(tx, draft_id))
    tx.audit("draft.deleted", "draft", draft_id)
    return await tx.reply({"deleted": True})


def _cell(value: str) -> str:
    """A name that begins like a formula would be run by a spreadsheet."""
    return f"'{value}" if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


@router.get("/drafts/{draft_id}/recipients.csv")
async def export_recipients(draft_id: uuid.UUID, tx: StaffTx, request: Request) -> Response:
    """The only place where whole numbers leave. Worked out now, not when the draft was
    written, so a guest who said no in between is not in it."""
    tx.require_owner()
    draft = await _draft(tx, draft_id)
    allowed = may_be_written_to(tx.tenant_id).subquery()
    rows = (
        await tx.db.execute(select(allowed).where(allowed.c.segments.contains([draft.segment])))
    ).all()
    vault = _vault(request)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["phone", "name", "language"])
    for row in rows:
        name = vault.open(row.name_sealed) if row.name_sealed else ""
        writer.writerow([vault.open(row.phone_sealed), _cell(name), row.lang])
    tx.audit("recipients.exported", "draft", draft.id, count=len(rows))
    return Response(
        "\ufeff" + out.getvalue(),  # the mark makes Excel read Hindi names correctly
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="guests-{draft.segment}.csv"',
            "Cache-Control": "no-store",
        },
    )
