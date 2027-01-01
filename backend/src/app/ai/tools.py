"""Everything the assistant can do. There is nothing else: the model can only name these.

None of them takes a restaurant, a table, a guest, a price or a total. Those come from the
signed session (`Ctx`) and from the database. Every tool opens its own short transaction, so
none is held while the model thinks.

A new tool must go into `SAFE` or `RISKY` at the end of this file; a test fails otherwise.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from langchain_core.tools import BaseTool, StructuredTool
from langgraph.runtime import get_runtime
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import Text, cast, func, select

from app import approvals, bookings, offers
from app.ai.chat import add_event
from app.ai.embed import Embedder
from app.ai.phrases import rupees
from app.ai.search import Filters, find
from app.db import Database
from app.errors import AppError
from app.menu import MenuOut, OptionGroupOut, is_available, load_groups
from app.models import MenuItem, Order, Policy, Tenant
from app.orders import CartOut, describe, read_cart, set_line, set_offer
from app.tickets import open_ticket

SPICE = ("not spicy", "mild", "spicy", "very spicy")


@dataclass(frozen=True)
class Ctx:
    """Who is asking. Made by the server from the session cookie; the model never sees it."""

    db: Database
    embedder: Embedder | None
    tenant_id: uuid.UUID
    diner_session_id: uuid.UUID
    table_session_id: uuid.UUID
    conversation_id: uuid.UUID
    turn: int
    # Called after a request to staff is saved, to take it to the point where it waits.
    kick_approval: Callable[[uuid.UUID], None] = lambda _: None


class ToolProblem(Exception):  # noqa: N818 - an answer for the model, not a crash
    """Tells the model what was wrong with its call."""


Code = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}$")]


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


def code_of(item_id: uuid.UUID) -> str:
    return str(item_id)[:8]


def _ctx() -> Ctx:
    return get_runtime(Ctx).context


async def _dish(db: Any, tenant_id: uuid.UUID, code: str) -> MenuItem:
    found = (
        await db.scalars(
            select(MenuItem).where(
                MenuItem.tenant_id == tenant_id,
                func.left(cast(MenuItem.id, Text), 8) == code,
                ~MenuItem.archived,
            )
        )
    ).all()
    if len(found) != 1:
        raise ToolProblem(f"There is no dish with the code {code}. Find it with search_menu.")
    item: MenuItem = found[0]
    return item


def _choices(groups: list[OptionGroupOut]) -> list[dict[str, Any]]:
    return [
        {
            "choice": g.name_en,
            "must_choose": g.min_select > 0,
            "options": [o.name_en for o in g.options if o.in_stock],
        }
        for g in groups
    ]


def _about(item: MenuItem, groups: list[OptionGroupOut]) -> dict[str, Any]:
    return {
        "code": code_of(item.id),
        "name": item.name_en,
        "name_hi": item.name_hi,
        "description": item.description_en,
        "diet": item.diet,
        "spice": SPICE[item.spice],
        "price": rupees(item.price_paise),
        "available": is_available(item),
        **({"choices": _choices(groups)} if groups else {}),
    }


def menu_for_prompt(menu: MenuOut) -> str:
    """The whole menu as text, one dish per line, for restaurants with a small menu."""
    out = []
    for category in menu.categories:
        out.append(f"# {category.name_en} / {category.name_hi}")
        for i in menu.items:
            if i.category_id != category.id:
                continue
            must = [g.name_en for g in i.option_groups if g.min_select > 0]
            out.append(
                " | ".join(
                    filter(
                        None,
                        (
                            code_of(i.id),
                            i.name_en,
                            i.name_hi,
                            i.name_roman,
                            i.description_en,
                            i.diet,
                            SPICE[i.spice],
                            rupees(i.price_paise),
                            f"must choose: {', '.join(must)}" if must else "",
                            "" if i.available else "NOT AVAILABLE",
                        ),
                    )
                )
            )
    return "\n".join(out)


# --- Menu ------------------------------------------------------------------


class SearchMenu(Args):
    query: str = Field(default="", max_length=100, description="Words of the dish or its taste")
    diet: Literal["veg", "vegan", "egg", "non_veg"] | None = Field(
        default=None, description="veg also finds vegan dishes"
    )
    min_spice: int | None = Field(default=None, ge=0, le=3, description="2 or more for spicy")
    max_spice: int | None = Field(default=None, ge=0, le=3, description="0 or 1 for not spicy")
    max_price_rupees: int | None = Field(default=None, ge=1, le=100_000)
    category: str | None = Field(default=None, max_length=60)


async def search_menu(
    query: str = "",
    diet: Any = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_price_rupees: int | None = None,
    category: str | None = None,
) -> Any:
    """Find dishes that are available right now. An empty list means there is none like that."""
    ctx = _ctx()
    limit = None if max_price_rupees is None else max_price_rupees * 100
    filters = Filters(diet, min_spice, max_spice, limit, category)
    # Before the transaction: the vector takes milliseconds of CPU and no database.
    vector = await ctx.embedder.query(query) if ctx.embedder and query.strip() else None
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        ids = await find(db, ctx.embedder, ctx.tenant_id, query, filters, vector=vector)
        rows = await db.scalars(
            select(MenuItem).where(MenuItem.tenant_id == ctx.tenant_id, MenuItem.id.in_(ids))
        )
        items = {i.id: i for i in rows}
        groups = await load_groups(db, ctx.tenant_id, ids)
    return {"dishes": [_about(items[i], groups.get(i, [])) for i in ids if i in items]}


class ShowDishes(Args):
    codes: list[Code] = Field(min_length=1, max_length=4)


async def show_dishes(codes: list[str]) -> Any:
    """Show dishes to the guest as cards with an Add button. Only available dishes appear."""
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        items = [await _dish(db, ctx.tenant_id, code) for code in dict.fromkeys(codes)]
        good = [i for i in items if is_available(i)]
        if good:
            await add_event(
                db,
                ctx.tenant_id,
                ctx.conversation_id,
                "dishes",
                turn=ctx.turn,
                ids=[str(i.id) for i in good],
            )
    return {
        "shown": [i.name_en for i in good],
        "not_available": [i.name_en for i in items if i not in good],
    }


class OneDish(Args):
    code: Code


async def allergen_info(code: str) -> Any:
    """What the restaurant has listed for a dish. The app writes the answer to the guest."""
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        item = await _dish(db, ctx.tenant_id, code)
    return {
        "dish": item.name_en,
        "dish_hi": item.name_hi,
        "known": item.allergens is not None,
        "listed": item.allergens,
    }


class ReadPolicies(Args):
    question: str = Field(min_length=2, max_length=200)


async def read_policies(question: str) -> Any:
    """What the restaurant says about opening hours, parking, allergies and similar."""
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        rows = list(
            await db.scalars(
                select(Policy)
                .where(Policy.tenant_id == ctx.tenant_id)
                .order_by(Policy.position)
                .limit(50)
            )
        )
    if ctx.embedder and len(rows) > 3:
        # A handful of short texts, so they are compared here and not stored as vectors.
        asked = await ctx.embedder.query(question)
        made = await ctx.embedder.passages(
            [f"{p.title_en}. {p.title_hi}. {p.body_en}" for p in rows]
        )
        near = [sum(a * b for a, b in zip(asked, v, strict=True)) for v in made]
        rows = [p for _, p in sorted(zip(near, rows, strict=True), key=lambda x: -x[0])[:3]]
    return {"texts": [{"title": p.title_en, "text": p.body_en, "text_hi": p.body_hi} for p in rows]}


# --- Cart ------------------------------------------------------------------


def _cart(cart: CartOut) -> dict[str, Any]:
    return {
        "lines": [
            {
                "code": code_of(x.menu_item_id),
                "name": x.name_en,
                "options": [o.name_en for o in x.options],
                "quantity": x.quantity,
                "available": x.available,
            }
            for x in cart.lines
        ],
        "offer": None
        if cart.offer is None
        else {"name": cart.offer.name_en, "not_counted_because": cart.offer.problem},
    }


async def see_cart() -> Any:
    """What is in the guest's cart now."""
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        return _cart(await read_cart(db, ctx.tenant_id, ctx.diner_session_id))


class SetQuantity(Args):
    code: Code
    quantity: int = Field(ge=0, le=50, description="How many there should be. 0 removes it")
    options: list[Annotated[str, StringConstraints(max_length=80)]] = Field(
        default=[], max_length=10, description="Names of the options the guest chose"
    )


async def set_quantity(code: str, quantity: int, options: list[str] | None = None) -> Any:
    """Make the cart hold this many of a dish. It does not send the order."""
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        item = await _dish(db, ctx.tenant_id, code)
        groups = (await load_groups(db, ctx.tenant_id, [item.id])).get(item.id, [])
        offered = {o.name_en.lower(): o.id for g in groups for o in g.options}
        chosen = []
        for option in options or []:
            if option.lower() not in offered:
                raise ToolProblem(f"{item.name_en} has no option {option!r}.")
            chosen.append(offered[option.lower()])
        if not chosen:
            # "Make it three" is about the line that is already there.
            cart = await read_cart(db, ctx.tenant_id, ctx.diner_session_id)
            lines = [x for x in cart.lines if x.menu_item_id == item.id]
            if len(lines) == 1:
                chosen = lines[0].option_ids
            elif len(lines) > 1 and quantity:
                raise ToolProblem("It is in the cart with different options. Ask which one.")
        try:
            cart = await set_line(
                db,
                ctx.tenant_id,
                ctx.diner_session_id,
                menu_item_id=item.id,
                option_ids=chosen,
                quantity=quantity,
            )
        except AppError as exc:
            if exc.body["code"] == "choose_options":
                raise ToolProblem(f"Ask the guest to choose first: {_choices(groups)}") from exc
            raise ToolProblem(str(exc.body["message"])) from exc
    return _cart(cart)


async def list_offers() -> Any:
    """The offers that run now. There are no other discounts."""
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        rows = await offers.running(db, ctx.tenant_id)
    return {
        "offers": [{"code": code_of(o.id), "name": o.name_en, "name_hi": o.name_hi} for o in rows]
    }


async def use_offer(code: str) -> Any:
    """Put a running offer on the cart. The app works out whether and how much it counts."""
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        offer = next(
            (o for o in await offers.running(db, ctx.tenant_id) if code_of(o.id) == code), None
        )
        if offer is None:
            raise ToolProblem("There is no such offer.")
        return _cart(await set_offer(db, ctx.tenant_id, ctx.diner_session_id, offer.id))


# --- After ordering, and people ---------------------------------------------


async def my_orders() -> Any:
    """What this table has ordered during this visit, and how far each order is."""
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        rows = (
            await db.scalars(
                select(Order)
                .where(
                    Order.tenant_id == ctx.tenant_id,
                    Order.table_session_id == ctx.table_session_id,
                )
                .order_by(Order.round.desc())
                .limit(10)
            )
        ).all()
        described = await describe(db, ctx.tenant_id, list(rows))
        mine = {o.id for o in rows if o.diner_session_id == ctx.diner_session_id}
    return {
        "orders": [
            {
                "round": o.round,
                "state": o.state,
                "sent_by_this_guest": o.id in mine,
                "dishes": [f"{x.quantity} x {x.name_en}" for x in o.lines],
            }
            for o in described
        ]
    }


class ReportProblem(Args):
    kind: Literal["complaint", "refund"]
    message: str = Field(min_length=2, max_length=300, description="What is wrong, in short")


async def _ticket(kind: Any, message: str) -> Any:
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        await open_ticket(
            db,
            ctx.tenant_id,
            table_session_id=ctx.table_session_id,
            diner_session_id=ctx.diner_session_id,
            kind=kind,
            message=message,
        )
    return {"staff_told": True}


async def report_problem(kind: str, message: str) -> Any:
    """Tell the staff about a complaint or a wish for money back. Moves no money."""
    return await _ticket(kind, message)


class GetStaff(Args):
    reason: str = Field(default="", max_length=300)


async def get_staff(reason: str = "") -> Any:
    """Call a person to the table."""
    return await _ticket("person", reason)


class AskToCancel(Args):
    round: int = Field(ge=1, le=1000, description="The order's round, from my_orders")
    reason: str = Field(default="", max_length=300, description="In short, in the guest's words")


async def ask_to_cancel(round: int, reason: str = "") -> Any:
    """Ask the staff to cancel an order of this guest that they have accepted. They decide."""
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        order_id = await db.scalar(
            select(Order.id).where(
                Order.tenant_id == ctx.tenant_id,
                Order.table_session_id == ctx.table_session_id,
                Order.round == round,
            )
        )
        if order_id is None:
            raise ToolProblem("This table has no such round. Look with my_orders.")
        try:
            row = await approvals.ask_to_cancel(
                db,
                ctx.tenant_id,
                diner_session_id=ctx.diner_session_id,
                table_session_id=ctx.table_session_id,
                order_id=order_id,
                source="assistant",
                reason=reason,
            )
        except AppError as exc:
            raise ToolProblem(_CANCEL_REFUSED.get(exc.body.get("state", ""), str(exc))) from exc
    ctx.kick_approval(row.id)
    return {"staff_asked": True}


_CANCEL_REFUSED = {
    "awaiting_staff": "Staff have not accepted it yet. The guest can cancel it with the button "
    "under their orders.",
    "ready": "It is ready, so it cannot be cancelled in the app. Call a person with get_staff.",
    "served": "It has been served, so it cannot be cancelled.",
    "cancelled": "It is cancelled already.",
    "rejected": "It was not accepted, so there is nothing to cancel.",
}


class AskForGift(Args):
    code: Code
    reason: str = Field(min_length=2, max_length=300, description="What went wrong, in short")


async def ask_for_gift(code: str, reason: str) -> Any:
    """Ask the staff to give a dish at no charge because something went wrong. They decide."""
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        item = await _dish(db, ctx.tenant_id, code)
        try:
            row = await approvals.ask_for_gift(
                db,
                ctx.tenant_id,
                diner_session_id=ctx.diner_session_id,
                table_session_id=ctx.table_session_id,
                item=item,
                source="assistant",
                reason=reason,
            )
        except AppError as exc:
            raise ToolProblem(
                "That cannot be given. Use report_problem, and do not mention a gift."
            ) from exc
    ctx.kick_approval(row.id)
    return {"staff_asked": True}


# --- Booking ---------------------------------------------------------------


class OfferBooking(Args):
    party_size: int = Field(ge=1, le=bookings.MAX_PARTY)
    day: date = Field(description="YYYY-MM-DD, in the restaurant's time")
    time: Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


async def offer_booking(party_size: int, day: date, time: str) -> Any:
    """Check a day and time and show the guest the booking form for it. It books nothing: the
    guest types name and number there, and staff confirm."""
    ctx = _ctx()
    async with ctx.db.tenant_tx(ctx.tenant_id) as db:
        tenant = await db.get_one(Tenant, ctx.tenant_id)
        if not tenant.bookings_enabled:
            raise ToolProblem("This restaurant takes no bookings here. Use get_staff.")
        rules = bookings.Rules.of(tenant)
        hours, minutes = time.split(":")
        starts_at = bookings.at(rules, day, int(hours) * 60 + int(minutes))
        why = bookings.check_time(rules, starts_at, datetime.now(UTC))
        if why:
            raise ToolProblem(_BOOKING_REFUSED[why])
        await add_event(
            db,
            ctx.tenant_id,
            ctx.conversation_id,
            "booking",
            turn=ctx.turn,
            slug=tenant.slug,
            party=party_size,
            day=day.isoformat(),
            starts_at=starts_at.isoformat(),
        )
    return {
        "form_shown": True,
        "large_party": bookings.needs_staff(rules, party_size),
        "note": "Nothing is booked yet. A table may still turn out to be taken.",
    }


_BOOKING_REFUSED = {
    "past": "That time has passed or is less than 30 minutes away.",
    "too_far": f"Bookings open {bookings.DAYS_AHEAD} days ahead.",
    "closed": "The restaurant takes no bookings at that time. read_policies has the hours.",
}


# --- After staff said yes ---------------------------------------------------


@dataclass(frozen=True)
class Approved:
    """Which approval is being carried out. Made by the server, like `Ctx`."""

    db: Database
    tenant_id: uuid.UUID
    approval_id: uuid.UUID


async def _carry_out(action: str, args: Args) -> Any:
    run = get_runtime(Approved).context
    why = await approvals.execute(
        run.db, run.tenant_id, run.approval_id, action, args.model_dump(mode="json")
    )
    return {"not_done_because": why}


class CancelAcceptedOrder(Args):
    order_id: uuid.UUID


async def cancel_accepted_order(order_id: uuid.UUID) -> Any:
    """Cancel an order that staff have accepted."""
    return await _carry_out(approvals.CANCEL, CancelAcceptedOrder(order_id=order_id))


class GiveItem(Args):
    menu_item_id: uuid.UUID
    price_paise: int = Field(ge=0)


async def give_item(menu_item_id: uuid.UUID, price_paise: int) -> Any:
    """Send one dish to the table at no charge."""
    return await _carry_out(
        approvals.GIFT, GiveItem(menu_item_id=menu_item_id, price_paise=price_paise)
    )


def _tool(function: Callable[..., Any], args: type[Args] = Args) -> BaseTool:
    return StructuredTool.from_function(
        coroutine=function, name=function.__name__, description=function.__doc__, args_schema=args
    )


def schema_of(tool: BaseTool) -> type[Args]:
    schema = tool.args_schema
    if not (isinstance(schema, type) and issubclass(schema, Args)):
        raise TypeError(f"{tool.name} needs a strict argument schema")
    return schema


SEARCH_MENU = _tool(search_menu, SearchMenu)
SHOW_DISHES = _tool(show_dishes, ShowDishes)
ALLERGEN_INFO = _tool(allergen_info, OneDish)
READ_POLICIES = _tool(read_policies, ReadPolicies)
SEE_CART = _tool(see_cart)
SET_QUANTITY = _tool(set_quantity, SetQuantity)
LIST_OFFERS = _tool(list_offers)
USE_OFFER = _tool(use_offer, OneDish)
MY_ORDERS = _tool(my_orders)
REPORT_PROBLEM = _tool(report_problem, ReportProblem)
GET_STAFF = _tool(get_staff, GetStaff)
ASK_TO_CANCEL = _tool(ask_to_cancel, AskToCancel)
ASK_FOR_GIFT = _tool(ask_for_gift, AskForGift)
OFFER_BOOKING = _tool(offer_booking, OfferBooking)

# Which tools each skill may use. The graph refuses any other call.
SKILLS: dict[str, tuple[BaseTool, ...]] = {
    "menu": (SEARCH_MENU, SHOW_DISHES, ALLERGEN_INFO, READ_POLICIES, LIST_OFFERS, GET_STAFF),
    "order": (
        SEARCH_MENU, SHOW_DISHES, SEE_CART, SET_QUANTITY, LIST_OFFERS, USE_OFFER, GET_STAFF,
    ),
    "support": (MY_ORDERS, ASK_TO_CANCEL, REPORT_PROBLEM, ASK_FOR_GIFT, SEARCH_MENU, GET_STAFF),
    "booking": (OFFER_BOOKING, READ_POLICIES, GET_STAFF),
}  # fmt: skip

# Used only by `approval_flow.py`, after staff said yes. No skill has them, so the model cannot
# even name them.
APPROVED_ONLY = (
    _tool(cancel_accepted_order, CancelAcceptedOrder),
    _tool(give_item, GiveItem),
)

# Reads, and changes the guest can make with a tap and undo with another: the draft cart,
# cards on the guest's own screen, calling a person, asking staff to decide something.
SAFE = frozenset(
    {
        "search_menu",
        "show_dishes",
        "allergen_info",
        "read_policies",
        "see_cart",
        "set_quantity",
        "list_offers",
        "use_offer",
        "my_orders",
        "report_problem",
        "get_staff",
        "ask_to_cancel",
        "ask_for_gift",
        "offer_booking",
    }
)
# Changes that staff must approve first.
RISKY = frozenset({"cancel_accepted_order", "give_item"})
