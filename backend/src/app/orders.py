"""Carts and orders. Every function runs inside the caller's transaction.

Locks are always taken in this order, so two requests can never wait for each other:
cart, table visit, order, approval, menu items (by ID), tenant counter.
"""

from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app import offers
from app.errors import AppError, not_found
from app.events import emit
from app.menu import OptionGroupOut, is_available, load_groups
from app.models import (
    Approval,
    AuditLog,
    Cart,
    CartLine,
    DiningTable,
    MenuItem,
    Offer,
    Order,
    OrderEvent,
    OrderLine,
    TableSession,
    Tenant,
    TenantCounter,
)
from app.money import PricedLine, totals
from app.order_states import (
    DINER_CANCELLED,
    TIMED_OUT,
    Actor,
    State,
    allowed,
    food_untouched,
)

MAX_LINES = 40
MAX_QUANTITY = 50
MAX_WAITING_PER_TABLE = 3


class TotalsOut(BaseModel):
    subtotal_paise: int
    discount_paise: int
    cgst_paise: int
    sgst_paise: int
    round_off_paise: int
    total_paise: int


class ChosenOption(BaseModel):
    id: uuid.UUID
    name_en: str
    name_hi: str
    price_delta_paise: int


class CartLineOut(BaseModel):
    menu_item_id: uuid.UUID
    option_ids: list[uuid.UUID]
    options: list[ChosenOption]
    name_en: str
    name_hi: str
    art: str
    diet: str
    quantity: int
    unit_price_paise: int
    line_total_paise: int
    available: bool


class CartOffer(BaseModel):
    id: uuid.UUID
    name_en: str
    name_hi: str
    min_subtotal_paise: int
    # Why it takes nothing off right now. None: it does.
    problem: str | None


class CartOut(BaseModel):
    id: uuid.UUID | None
    version: int
    item_count: int
    lines: list[CartLineOut]
    offer: CartOffer | None
    totals: TotalsOut


class OrderLineOut(BaseModel):
    name_en: str
    name_hi: str
    diet: str
    options: list[ChosenOption]
    quantity: int
    unit_price_paise: int
    line_total_paise: int


class OrderOut(BaseModel):
    id: uuid.UUID
    number: int
    round: int
    table: str
    state: State
    close_reason: str | None
    flags: list[str]
    item_count: int
    lines: list[OrderLineOut]
    offer_name_en: str | None
    offer_name_hi: str | None
    totals: TotalsOut
    submitted_at: datetime
    expires_at: datetime
    acknowledged_at: datetime | None
    state_changed_at: datetime


class CancelRequest(BaseModel):
    """The guest's latest wish to cancel an accepted order, and how it went."""

    status: str
    outcome: str | None


class DinerOrderOut(OrderOut):
    mine: bool
    gift: bool
    cancel_request: CancelRequest | None


# --- Cart ------------------------------------------------------------------


@dataclass
class _Line:
    item: MenuItem
    options: list[ChosenOption]
    option_ids: list[uuid.UUID]
    quantity: int
    valid: bool  # dish on sale and every chosen option still offered

    @property
    def unit_paise(self) -> int:
        return self.item.price_paise + sum(o.price_delta_paise for o in self.options)


def _choose(groups: list[OptionGroupOut], ids: list[uuid.UUID]) -> tuple[list[ChosenOption], bool]:
    """The chosen options in menu order, and whether the choice follows the rules."""
    chosen: list[ChosenOption] = []
    valid = True
    for group in groups:
        picked = [o for o in group.options if o.id in ids]
        chosen += [ChosenOption(**o.model_dump(exclude={"in_stock"})) for o in picked]
        valid &= group.min_select <= len(picked) <= group.max_select
        valid &= all(o.in_stock for o in picked)
    return chosen, valid and len(chosen) == len(ids)


async def _load_lines(db: AsyncSession, cart: Cart, *, lock_items: bool = False) -> list[_Line]:
    rows = (
        await db.scalars(
            select(CartLine)
            .where(CartLine.tenant_id == cart.tenant_id, CartLine.cart_id == cart.id)
            .order_by(CartLine.created_at, CartLine.id)
        )
    ).all()
    ids = sorted({r.menu_item_id for r in rows})
    query = (
        select(MenuItem)
        .where(MenuItem.tenant_id == cart.tenant_id, MenuItem.id.in_(ids))
        .order_by(MenuItem.id)
        .execution_options(populate_existing=True)
    )
    if lock_items:
        query = query.with_for_update()
    items = {i.id: i for i in await db.scalars(query)}
    groups = await load_groups(db, cart.tenant_id, ids)
    lines = []
    for row in rows:
        item = items[row.menu_item_id]
        options, valid = _choose(groups.get(item.id, []), row.option_ids)
        lines.append(
            _Line(item, options, row.option_ids, row.quantity, valid and is_available(item))
        )
    return lines


def _totals(lines: list[_Line], discount_paise: int) -> TotalsOut:
    priced = [PricedLine(x.unit_paise, x.quantity, x.item.tax_rate_bp) for x in lines]
    return TotalsOut(**vars(totals(priced, discount_paise)))


async def _offer(
    db: AsyncSession, cart: Cart, lines: list[_Line]
) -> tuple[Offer | None, int, str | None]:
    """The offer on a cart, what it takes off, and why not."""
    if cart.offer_id is None:
        return None, 0, None
    offer = await db.get_one(Offer, cart.offer_id)
    priced = [(x.item.category_id, x.unit_paise * x.quantity) for x in lines]
    return offer, *offers.worth(offer, priced, datetime.now(UTC))


async def _cart_out(db: AsyncSession, cart: Cart | None, lines: list[_Line]) -> CartOut:
    offer, discount, problem = await _offer(db, cart, lines) if cart else (None, 0, None)
    wanted = Counter[uuid.UUID]()
    for line in lines:
        wanted[line.item.id] += line.quantity
    return CartOut(
        id=cart.id if cart else None,
        version=cart.version if cart else 0,
        item_count=sum(x.quantity for x in lines),
        lines=[
            CartLineOut(
                menu_item_id=x.item.id,
                option_ids=x.option_ids,
                options=x.options,
                name_en=x.item.name_en,
                name_hi=x.item.name_hi,
                art=x.item.art,
                diet=x.item.diet,
                quantity=x.quantity,
                unit_price_paise=x.unit_paise,
                line_total_paise=x.unit_paise * x.quantity,
                available=x.valid
                and (x.item.stock_count is None or x.item.stock_count >= wanted[x.item.id]),
            )
            for x in lines
        ],
        offer=CartOffer(
            id=offer.id,
            name_en=offer.name_en,
            name_hi=offer.name_hi,
            min_subtotal_paise=offer.min_subtotal_paise,
            problem=problem,
        )
        if offer
        else None,
        totals=_totals(lines, discount),
    )


def _open_cart(tenant_id: uuid.UUID, diner_session_id: uuid.UUID) -> Any:
    return select(Cart).where(
        Cart.tenant_id == tenant_id,
        Cart.diner_session_id == diner_session_id,
        Cart.submitted_at.is_(None),
    )


async def read_cart(db: AsyncSession, tenant_id: uuid.UUID, diner_session_id: uuid.UUID) -> CartOut:
    cart: Cart | None = await db.scalar(_open_cart(tenant_id, diner_session_id))
    return await _cart_out(db, cart, await _load_lines(db, cart) if cart else [])


async def _own_cart(db: AsyncSession, tenant_id: uuid.UUID, diner_session_id: uuid.UUID) -> Cart:
    """This phone's open cart, made if there is none, locked."""
    query = _open_cart(tenant_id, diner_session_id).with_for_update()
    cart: Cart | None = await db.scalar(query)
    if cart is None:
        await db.execute(
            pg_insert(Cart)
            .values(tenant_id=tenant_id, diner_session_id=diner_session_id)
            .on_conflict_do_nothing()
        )
        cart = (await db.scalars(query)).one()
    return cart


async def set_offer(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    diner_session_id: uuid.UUID,
    offer_id: uuid.UUID | None,
) -> CartOut:
    """Put one of the owner's offers on the cart, or take it off. An offer that is not
    worth anything yet may stay: the cart says why, and it starts to count when it can."""
    cart = await _own_cart(db, tenant_id, diner_session_id)
    if offer_id is not None and offer_id not in {o.id for o in await offers.running(db, tenant_id)}:
        raise not_found("Offer")
    if cart.offer_id != offer_id:
        cart.offer_id = offer_id
        cart.version += 1
    await db.flush()
    return await _cart_out(db, cart, await _load_lines(db, cart))


async def set_line(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    diner_session_id: uuid.UUID,
    *,
    menu_item_id: uuid.UUID,
    option_ids: list[uuid.UUID],
    quantity: int,
) -> CartOut:
    """Set how many of one dish (with these options) are in the cart; 0 removes it.

    It says "make it 3", not "add 1", so sending it twice is harmless.
    """
    cart = await _own_cart(db, tenant_id, diner_session_id)
    option_ids = sorted(set(option_ids))
    row = await db.scalar(
        select(CartLine).where(
            CartLine.tenant_id == tenant_id,
            CartLine.cart_id == cart.id,
            CartLine.menu_item_id == menu_item_id,
            CartLine.option_ids == option_ids,
        )
    )
    if quantity > (row.quantity if row else 0):  # taking less is always fine
        item = await db.scalar(
            select(MenuItem).where(MenuItem.tenant_id == tenant_id, MenuItem.id == menu_item_id)
        )
        if item is None or item.archived:
            raise not_found("Dish")
        groups = (await load_groups(db, tenant_id, [item.id])).get(item.id, [])
        if not is_available(item):
            raise _unavailable([item])
        if not _choose(groups, option_ids)[1]:
            raise AppError(422, "choose_options", "Choose the options for this dish.")
    if row is None and quantity > 0:
        count = await db.scalar(
            select(func.count())
            .select_from(CartLine)
            .where(CartLine.tenant_id == tenant_id, CartLine.cart_id == cart.id)
        )
        if (count or 0) >= MAX_LINES:
            raise AppError(422, "cart_full", "That is a lot of dishes. Ask staff for help.")
        db.add(
            CartLine(
                tenant_id=tenant_id,
                cart_id=cart.id,
                menu_item_id=menu_item_id,
                option_ids=option_ids,
                quantity=quantity,
                # The transaction's own clock would give several lines the same time.
                created_at=datetime.now(UTC),
            )
        )
        cart.version += 1
    elif row is not None and quantity != row.quantity:
        if quantity == 0:
            await db.delete(row)
        else:
            row.quantity = quantity
        cart.version += 1
    await db.flush()
    return await _cart_out(db, cart, await _load_lines(db, cart))


def _unavailable(items: list[MenuItem]) -> AppError:
    return AppError(
        409,
        "items_unavailable",
        "Some dishes ran out.",
        items=[
            {
                "id": str(i.id),
                "name_en": i.name_en,
                "name_hi": i.name_hi,
                "left": (i.stock_count or 0) if is_available(i) else 0,
            }
            for i in items
        ],
    )


# --- Submit ----------------------------------------------------------------


async def submit_cart(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    diner_session_id: uuid.UUID,
    table_session_id: uuid.UUID,
    *,
    cart_id: uuid.UUID,
    version: int,
    expected_total_paise: int,
) -> Order:
    """Turn a cart into one order, or refuse and change nothing.

    A double tap waits for the cart's lock and then finds the order already there.
    """
    cart = await db.scalar(
        select(Cart)
        .where(
            Cart.tenant_id == tenant_id,
            Cart.id == cart_id,
            Cart.diner_session_id == diner_session_id,
        )
        .with_for_update()
    )
    if cart is None:
        raise not_found("Cart")
    existing = await db.scalar(
        select(Order).where(
            Order.tenant_id == tenant_id, Order.cart_id == cart_id, Order.cart_version == version
        )
    )
    if existing:
        return existing
    if cart.submitted_at is not None or cart.version != version:
        raise AppError(409, "cart_changed", "Your order changed. Check it and send again.")

    # One submit at a time per table, so round numbers and the limit below are exact.
    visit = await db.scalar(
        select(TableSession)
        .where(
            TableSession.tenant_id == tenant_id,
            TableSession.id == table_session_id,
            TableSession.closed_at.is_(None),
        )
        .with_for_update()
    )
    if visit is None:
        raise AppError(401, "session_ended", "This visit has ended. Scan the code again.")
    rounds, waiting = (
        await db.execute(
            select(
                func.coalesce(func.max(Order.round), 0),
                func.count().filter(Order.state == State.AWAITING),
            ).where(Order.tenant_id == tenant_id, Order.table_session_id == table_session_id)
        )
    ).one()
    if waiting >= MAX_WAITING_PER_TABLE:
        raise AppError(409, "too_many_waiting", "Staff have not answered your last orders yet.")

    # From here the stock and prices cannot move until we commit.
    lines = await _load_lines(db, cart, lock_items=True)
    if not lines:
        raise AppError(422, "cart_empty", "There is nothing to send.")
    wanted = Counter[uuid.UUID]()
    for line in lines:
        wanted[line.item.id] += line.quantity
    short = {
        line.item.id: line.item
        for line in lines
        if not line.valid
        or (line.item.stock_count is not None and line.item.stock_count < wanted[line.item.id])
    }
    if short:
        raise _unavailable(list(short.values()))
    offer, discount, _ = await _offer(db, cart, lines)
    sums = _totals(lines, discount)
    if sums.total_paise != expected_total_paise:
        raise AppError(
            409,
            "price_changed",
            "A price changed. Check the new total and send again.",
            total_paise=sums.total_paise,
        )
    for item in {line.item.id: line.item for line in lines}.values():
        if item.stock_count is not None:
            item.stock_count -= wanted[item.id]

    tenant = await db.get_one(Tenant, tenant_id)
    count = sum(line.quantity for line in lines)
    flags = []
    if count > tenant.flag_items:
        flags.append("many_items")
    if sums.total_paise > tenant.flag_value_paise:
        flags.append("high_value")
    now = datetime.now(UTC)
    await db.flush()
    number = await _next_number(db, tenant_id)
    order = Order(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        table_session_id=table_session_id,
        diner_session_id=diner_session_id,
        cart_id=cart.id,
        cart_version=version,
        number=number,
        round=rounds + 1,
        state=State.AWAITING,
        flags=flags,
        item_count=count,
        submitted_at=now,
        state_changed_at=now,
        expires_at=now + timedelta(seconds=tenant.accept_timeout_s),
        offer_name_en=offer.name_en if offer and discount else None,
        offer_name_hi=offer.name_hi if offer and discount else None,
        **sums.model_dump(),
    )
    db.add(order)
    await db.flush()
    for position, line in enumerate(lines):
        db.add(
            OrderLine(
                tenant_id=tenant_id,
                order_id=order.id,
                position=position,
                menu_item_id=line.item.id,
                name_en=line.item.name_en,
                name_hi=line.item.name_hi,
                diet=line.item.diet,
                options=[o.model_dump(mode="json") for o in line.options],
                unit_price_paise=line.unit_paise,
                quantity=line.quantity,
                line_total_paise=line.unit_paise * line.quantity,
                tax_rate_bp=line.item.tax_rate_bp,
            )
        )
    cart.submitted_at = now
    _record(db, order, None, State.AWAITING, Actor.DINER, diner_session_id, None)
    await emit(db, tenant_id, "order", order_id=order.id, table_session_id=table_session_id)
    if any(line.item.stock_count is not None for line in lines):
        await emit(db, tenant_id, "menu")
    return order


async def add_gift(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    *,
    table_session_id: uuid.UUID,
    diner_session_id: uuid.UUID,
    menu_item_id: uuid.UUID,
    staff_user_id: uuid.UUID | None,
) -> Order:
    """A round of its own with one dish at no charge, accepted already. The caller has
    checked everything and holds the locks on the visit and the dish."""
    item = await db.get_one(MenuItem, menu_item_id, populate_existing=True)
    if item.stock_count is not None:
        item.stock_count -= 1
    now = datetime.now(UTC)
    cart = Cart(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        diner_session_id=diner_session_id,
        version=1,
        submitted_at=now,
    )
    db.add(cart)
    rounds = await db.scalar(
        select(func.coalesce(func.max(Order.round), 0)).where(
            Order.tenant_id == tenant_id, Order.table_session_id == table_session_id
        )
    )
    await db.flush()
    nothing = TotalsOut(**vars(totals([PricedLine(0, 1, item.tax_rate_bp)], 0)))
    order = Order(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        table_session_id=table_session_id,
        diner_session_id=diner_session_id,
        cart_id=cart.id,
        cart_version=1,
        number=await _next_number(db, tenant_id),
        round=(rounds or 0) + 1,
        state=State.ACCEPTED,
        flags=["gift"],
        item_count=1,
        submitted_at=now,
        state_changed_at=now,
        expires_at=now,
        **nothing.model_dump(),
    )
    db.add(order)
    await db.flush()
    db.add(
        OrderLine(
            tenant_id=tenant_id,
            order_id=order.id,
            position=0,
            menu_item_id=item.id,
            name_en=item.name_en,
            name_hi=item.name_hi,
            diet=item.diet,
            options=[],
            unit_price_paise=0,
            quantity=1,
            line_total_paise=0,
            tax_rate_bp=item.tax_rate_bp,
        )
    )
    _record(db, order, None, State.ACCEPTED, Actor.STAFF, staff_user_id, "gift")
    await emit(db, tenant_id, "order", order_id=order.id, table_session_id=table_session_id)
    if item.stock_count is not None:
        await emit(db, tenant_id, "menu")
    return order


async def _next_number(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    """Locks the tenant's counter until commit, so call it late."""
    return (
        await db.execute(
            update(TenantCounter)
            .where(TenantCounter.tenant_id == tenant_id)
            .values(order_number=TenantCounter.order_number + 1)
            .returning(TenantCounter.order_number)
        )
    ).scalar_one()


# --- Moving an order along -------------------------------------------------


def _record(
    db: AsyncSession,
    order: Order,
    before: State | None,
    after: State,
    actor: Actor,
    actor_id: uuid.UUID | None,
    reason: str | None,
) -> None:
    db.add(
        OrderEvent(
            tenant_id=order.tenant_id,
            order_id=order.id,
            actor_type=actor,
            actor_id=actor_id,
            from_state=before,
            to_state=after,
            reason=reason,
        )
    )


async def move(
    db: AsyncSession,
    order: Order,
    after: State,
    *,
    actor: Actor,
    actor_id: uuid.UUID | None,
    reason: str | None = None,
) -> bool:
    """Apply one transition. `order` must be locked by the caller.

    False if the order is already there: the second of two people finds the work done.
    """
    before = State(order.state)
    if before == after:
        return False
    if not allowed(before, after, actor):
        raise AppError(409, "order_moved_on", "This order has moved on.", state=before)
    closing = after in (State.REJECTED, State.CANCELLED)
    if closing or after == State.READY:
        await _close_question(db, order, after)
    order.state = after
    order.state_changed_at = datetime.now(UTC)
    order.close_reason = reason if closing else None
    _record(db, order, before, after, actor, actor_id, reason)
    menu_changed = False
    if closing and food_untouched(before):
        menu_changed = await _put_back(db, order)
    await emit(
        db,
        order.tenant_id,
        "order",
        order_id=order.id,
        table_session_id=order.table_session_id,
    )
    if menu_changed:
        await emit(db, order.tenant_id, "menu")
    return True


async def _close_question(db: AsyncSession, order: Order, after: State) -> None:
    """A request to cancel this order has nothing left to ask, so staff need not answer it.
    The approval's own steps then tell the guest."""
    closed = await db.scalar(
        update(Approval)
        .where(
            Approval.tenant_id == order.tenant_id,
            Approval.order_id == order.id,
            Approval.status == "pending",
        )
        .values(
            status="stopped",
            outcome="order_ready" if after == State.READY else "order_closed",
            decided_at=datetime.now(UTC),
        )
        .returning(Approval.id)
    )
    if closed:
        db.add(
            AuditLog(
                tenant_id=order.tenant_id,
                actor_type=Actor.SYSTEM,
                action="approval.stopped",
                subject_type="approval",
                subject_id=closed,
                detail={"order_state": after},
            )
        )


async def _put_back(db: AsyncSession, order: Order) -> bool:
    rows = await db.execute(
        select(OrderLine.menu_item_id, func.sum(OrderLine.quantity))
        .where(OrderLine.tenant_id == order.tenant_id, OrderLine.order_id == order.id)
        .group_by(OrderLine.menu_item_id)
    )
    quantities = {item_id: int(quantity) for item_id, quantity in rows}
    counted = (
        await db.scalars(
            select(MenuItem)
            .where(
                MenuItem.tenant_id == order.tenant_id,
                MenuItem.id.in_(quantities),
                MenuItem.stock_count.is_not(None),
            )
            .order_by(MenuItem.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    for item in counted:
        item.stock_count = (item.stock_count or 0) + quantities[item.id]
    return bool(counted)


async def lock_order(
    db: AsyncSession, tenant_id: uuid.UUID, order_id: uuid.UUID, *, skip_locked: bool = False
) -> Order | None:
    order: Order | None = await db.scalar(
        select(Order)
        .where(Order.tenant_id == tenant_id, Order.id == order_id)
        .with_for_update(skip_locked=skip_locked)
        .execution_options(populate_existing=True)
    )
    return order


async def cancel_by_diner(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    diner_session_id: uuid.UUID,
    table_session_id: uuid.UUID,
    order_id: uuid.UUID,
) -> Order:
    order = await lock_order(db, tenant_id, order_id)
    if order is None or order.table_session_id != table_session_id:
        raise not_found("Order")  # another table's order does not exist for this phone
    if order.diner_session_id != diner_session_id:
        raise AppError(403, "not_your_order", "Only the phone that sent it can cancel it.")
    if order.state not in (State.AWAITING, State.CANCELLED):
        raise AppError(409, "ask_staff", "Ask staff to cancel this.", state=order.state)
    await move(
        db,
        order,
        State.CANCELLED,
        actor=Actor.DINER,
        actor_id=diner_session_id,
        reason=DINER_CANCELLED,
    )
    return order


async def time_out_waiting(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    """Close orders nobody answered. An order that staff are accepting right now is
    locked, so it is skipped, and on the next pass it is no longer waiting."""
    ids = (
        await db.scalars(
            select(Order.id)
            .where(
                Order.tenant_id == tenant_id,
                Order.state == State.AWAITING,
                Order.expires_at <= datetime.now(UTC),
            )
            .order_by(Order.submitted_at)
            .limit(50)
        )
    ).all()
    done = 0
    for order_id in ids:
        order = await lock_order(db, tenant_id, order_id, skip_locked=True)
        if order is not None and order.state == State.AWAITING:
            await move(
                db, order, State.REJECTED, actor=Actor.SYSTEM, actor_id=None, reason=TIMED_OUT
            )
            done += 1
    return done


# --- Reading orders --------------------------------------------------------


async def describe(db: AsyncSession, tenant_id: uuid.UUID, orders: list[Order]) -> list[OrderOut]:
    if not orders:
        return []
    lines: dict[uuid.UUID, list[OrderLineOut]] = {}
    for row in await db.scalars(
        select(OrderLine)
        .where(OrderLine.tenant_id == tenant_id, OrderLine.order_id.in_([o.id for o in orders]))
        .order_by(OrderLine.position)
    ):
        lines.setdefault(row.order_id, []).append(
            OrderLineOut(
                name_en=row.name_en,
                name_hi=row.name_hi,
                diet=row.diet,
                options=[ChosenOption.model_validate(o) for o in row.options],
                quantity=row.quantity,
                unit_price_paise=row.unit_price_paise,
                line_total_paise=row.line_total_paise,
            )
        )
    visits = await db.execute(
        select(TableSession.id, DiningTable.label)
        .join(DiningTable, DiningTable.id == TableSession.table_id)
        .where(
            TableSession.tenant_id == tenant_id,
            TableSession.id.in_({o.table_session_id for o in orders}),
        )
    )
    labels = {row.id: row.label for row in visits}
    return [
        OrderOut(
            id=o.id,
            number=o.number,
            round=o.round,
            table=labels[o.table_session_id],
            state=State(o.state),
            close_reason=o.close_reason,
            flags=o.flags,
            item_count=o.item_count,
            lines=lines.get(o.id, []),
            offer_name_en=o.offer_name_en,
            offer_name_hi=o.offer_name_hi,
            totals=TotalsOut(
                subtotal_paise=o.subtotal_paise,
                discount_paise=o.discount_paise,
                cgst_paise=o.cgst_paise,
                sgst_paise=o.sgst_paise,
                round_off_paise=o.round_off_paise,
                total_paise=o.total_paise,
            ),
            submitted_at=o.submitted_at,
            expires_at=o.expires_at,
            acknowledged_at=o.acknowledged_at,
            state_changed_at=o.state_changed_at,
        )
        for o in orders
    ]
