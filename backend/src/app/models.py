"""Tables. Money is integer paise, time is UTC (timestamptz).

Every tenant table uses `tenant_fk`: the foreign key includes tenant_id, so a row
can never point at another tenant's row. (Postgres foreign key checks ignore
row-level security, so a plain key would allow it.)
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, ExcludeConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {  # noqa: RUF012 - SQLAlchemy reads this as a plain attribute
        datetime: DateTime(timezone=True),
        str: Text,
        list[str]: ARRAY(Text),
        dict[str, Any]: JSONB,
    }


def tenant_fk(
    column: str, target: str, *, ondelete: str | None = "CASCADE"
) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{target}.tenant_id", f"{target}.id"], ondelete=ondelete
    )


class IdMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )


class TenantMixin(IdMixin):
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))


class CreatedMixin:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Tenant(IdMixin, CreatedMixin, Base):
    __tablename__ = "tenants"

    slug: Mapped[str] = mapped_column(unique=True)
    name_en: Mapped[str]
    name_hi: Mapped[str] = mapped_column(server_default="")
    timezone: Mapped[str] = mapped_column(server_default="Asia/Kolkata")
    # How long staff have to answer a new order, and which orders get a flag.
    accept_timeout_s: Mapped[int] = mapped_column(server_default="300")
    flag_items: Mapped[int] = mapped_column(server_default="20")
    flag_value_paise: Mapped[int] = mapped_column(server_default="500000")
    # The owner's switch. Ordering by tap does not depend on it.
    ai_enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    # How long a question to staff stays open, and what may be given away per visit. 0: nothing.
    approval_timeout_s: Mapped[int] = mapped_column(server_default="600")
    goodwill_limit_paise: Mapped[int] = mapped_column(server_default="0")
    # Bookings from the public link. Minutes since midnight of the day of service, so a
    # closing time after midnight is more than 1440. Weekdays as in ISO: 1 is Monday.
    bookings_enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    booking_opens_min: Mapped[int] = mapped_column(server_default="720")
    booking_closes_min: Mapped[int] = mapped_column(server_default="1380")
    booking_closed_weekdays: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), server_default=text("'{}'")
    )
    booking_max_party: Mapped[int] = mapped_column(server_default="8")
    booking_stay_min: Mapped[int] = mapped_column(server_default="90")
    # Spent within 180 days to count as a "high value" guest.
    high_value_paise: Mapped[int] = mapped_column(server_default="500000")


class TenantDirectory(Base):
    """Slug to tenant ID, readable before a tenant is known. Nothing else belongs here:
    it is the one table with a tenant_id and no row-level security."""

    __tablename__ = "tenant_directory"

    slug: Mapped[str] = mapped_column(primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), unique=True
    )


class MenuCategory(TenantMixin, Base):
    __tablename__ = "menu_categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        Index(None, "tenant_id", "position"),
    )

    name_en: Mapped[str]
    name_hi: Mapped[str]
    position: Mapped[int] = mapped_column(server_default="0")


class MenuItem(TenantMixin, CreatedMixin, Base):
    __tablename__ = "menu_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        tenant_fk("category_id", "menu_categories", ondelete=None),
        CheckConstraint("price_paise >= 0", name="price_not_negative"),
        CheckConstraint("tax_rate_bp BETWEEN 0 AND 10000", name="tax_rate_range"),
        CheckConstraint("stock_count IS NULL OR stock_count >= 0", name="stock_not_negative"),
        CheckConstraint("diet IN ('veg','vegan','egg','non_veg')", name="diet_known"),
        CheckConstraint("spice BETWEEN 0 AND 3", name="spice_range"),
        Index(None, "tenant_id", "category_id", "position"),
    )

    category_id: Mapped[uuid.UUID]
    position: Mapped[int] = mapped_column(server_default="0")
    name_en: Mapped[str]
    name_hi: Mapped[str]
    name_roman: Mapped[str] = mapped_column(server_default="")
    description_en: Mapped[str] = mapped_column(server_default="")
    description_hi: Mapped[str] = mapped_column(server_default="")
    price_paise: Mapped[int]
    tax_rate_bp: Mapped[int] = mapped_column(server_default="500")
    diet: Mapped[str]
    spice: Mapped[int] = mapped_column(server_default="0")
    # NULL means "the restaurant has not told us". An empty list means "told us: none of
    # the listed allergens". The two must never be shown the same way.
    allergens: Mapped[list[str] | None]
    art: Mapped[str] = mapped_column(server_default="")
    in_stock: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    # Portions left; NULL means not counted.
    stock_count: Mapped[int | None]
    archived: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class MenuOptionGroup(TenantMixin, Base):
    __tablename__ = "menu_option_groups"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        tenant_fk("menu_item_id", "menu_items"),
        CheckConstraint("min_select >= 0 AND max_select >= min_select", name="select_range"),
        Index(None, "tenant_id", "menu_item_id"),
    )

    menu_item_id: Mapped[uuid.UUID]
    position: Mapped[int] = mapped_column(server_default="0")
    name_en: Mapped[str]
    name_hi: Mapped[str]
    min_select: Mapped[int] = mapped_column(Integer, server_default="0")
    max_select: Mapped[int] = mapped_column(Integer, server_default="1")


class MenuOption(TenantMixin, Base):
    __tablename__ = "menu_options"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        tenant_fk("group_id", "menu_option_groups"),
        Index(None, "tenant_id", "group_id"),
    )

    group_id: Mapped[uuid.UUID]
    position: Mapped[int] = mapped_column(server_default="0")
    name_en: Mapped[str]
    name_hi: Mapped[str]
    price_delta_paise: Mapped[int] = mapped_column(server_default="0")
    in_stock: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class StaffUser(TenantMixin, CreatedMixin, Base):
    __tablename__ = "staff_users"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "username"),
        CheckConstraint("role IN ('owner','staff')", name="role_known"),
        CheckConstraint("username = lower(username)", name="username_lower"),
    )

    username: Mapped[str]
    display_name: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[str]
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class StaffSession(TenantMixin, CreatedMixin, Base):
    __tablename__ = "staff_sessions"
    __table_args__ = (
        tenant_fk("staff_user_id", "staff_users"),
        Index(None, "tenant_id", "staff_user_id"),
    )

    staff_user_id: Mapped[uuid.UUID]
    # SHA-256 of the cookie secret. A leaked table cannot be used to sign in.
    token_hash: Mapped[bytes] = mapped_column(unique=True)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class DiningTable(TenantMixin, CreatedMixin, Base):
    __tablename__ = "dining_tables"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "label"),
        CheckConstraint("seats BETWEEN 1 AND 50", name="seats_range"),
    )

    label: Mapped[str]
    seats: Mapped[int] = mapped_column(server_default="4")
    # Part of the signed QR token. Adding one makes every older code useless.
    code_version: Mapped[int] = mapped_column(server_default="1")
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class TableSession(TenantMixin, Base):
    """One party's visit to one table. Every order round during the visit links here."""

    __tablename__ = "table_sessions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        tenant_fk("table_id", "dining_tables"),
        Index(
            "uq_table_sessions_one_open",
            "tenant_id",
            "table_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
    )

    table_id: Mapped[uuid.UUID]
    opened_at: Mapped[datetime] = mapped_column(server_default=func.now())
    closed_at: Mapped[datetime | None]


class DinerSession(TenantMixin, CreatedMixin, Base):
    """One phone at one table."""

    __tablename__ = "diner_sessions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        tenant_fk("table_session_id", "table_sessions"),
        # A deleted guest leaves the orders behind, without a name on them.
        tenant_fk("customer_id", "customers", ondelete="SET NULL (customer_id)"),
        Index(None, "tenant_id", "table_session_id"),
        Index(None, "tenant_id", "customer_id"),
    )

    table_session_id: Mapped[uuid.UUID]
    # Only if the guest asked to be remembered on this phone.
    customer_id: Mapped[uuid.UUID | None]
    token_hash: Mapped[bytes] = mapped_column(unique=True)
    code_version: Mapped[int]
    expires_at: Mapped[datetime]


class AuditLog(TenantMixin, Base):
    """Append-only: the app role may INSERT and SELECT, never UPDATE or DELETE."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index(None, "tenant_id", "at"),
        Index(None, "tenant_id", "subject_type", "subject_id"),
    )

    at: Mapped[datetime] = mapped_column(server_default=func.now())
    actor_type: Mapped[str]
    actor_id: Mapped[uuid.UUID | None]
    action: Mapped[str]
    subject_type: Mapped[str]
    subject_id: Mapped[uuid.UUID | None]
    detail: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))


class IdempotencyKey(Base):
    """The first response to a request, kept so that a repeat returns the same one."""

    __tablename__ = "idempotency_keys"
    __table_args__ = (Index(None, "tenant_id", "created_at"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    actor: Mapped[str] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    request_hash: Mapped[bytes]
    status_code: Mapped[int | None]
    response: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Cart(TenantMixin, CreatedMixin, Base):
    """A draft on one phone. `version` goes up with every change; (id, version) names
    exactly what the diner saw, and is what makes submitting safe to repeat."""

    __tablename__ = "carts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        tenant_fk("diner_session_id", "diner_sessions"),
        tenant_fk("offer_id", "offers", ondelete=None),
        Index(None, "tenant_id", "offer_id"),
        Index(
            "uq_carts_one_open",
            "tenant_id",
            "diner_session_id",
            unique=True,
            postgresql_where=text("submitted_at IS NULL"),
        ),
    )

    diner_session_id: Mapped[uuid.UUID]
    version: Mapped[int] = mapped_column(server_default="1")
    submitted_at: Mapped[datetime | None]
    offer_id: Mapped[uuid.UUID | None]


class CartLine(TenantMixin, CreatedMixin, Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        tenant_fk("cart_id", "carts"),
        tenant_fk("menu_item_id", "menu_items"),
        UniqueConstraint("tenant_id", "cart_id", "menu_item_id", "option_ids"),
        Index(None, "tenant_id", "menu_item_id"),
        CheckConstraint("quantity BETWEEN 1 AND 50", name="quantity_range"),
    )

    cart_id: Mapped[uuid.UUID]
    menu_item_id: Mapped[uuid.UUID]
    quantity: Mapped[int]
    option_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(Uuid))  # sorted


class Order(TenantMixin, Base):
    """One round. Later rounds from the same visit share `table_session_id`."""

    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        # The database's own guarantee that one cart becomes one order.
        UniqueConstraint("tenant_id", "cart_id", "cart_version"),
        UniqueConstraint("tenant_id", "number"),
        UniqueConstraint("tenant_id", "table_session_id", "round"),
        tenant_fk("table_session_id", "table_sessions"),
        tenant_fk("diner_session_id", "diner_sessions"),
        tenant_fk("cart_id", "carts"),
        Index(None, "tenant_id", "diner_session_id"),
        Index(None, "tenant_id", "state", "submitted_at"),
        CheckConstraint(
            "state IN ('awaiting_staff','accepted','preparing','ready','served',"
            "'rejected','cancelled')",
            name="state_known",
        ),
        CheckConstraint(
            "(state IN ('rejected','cancelled')) = (close_reason IS NOT NULL)",
            name="closed_has_reason",
        ),
        CheckConstraint(
            "total_paise = subtotal_paise - discount_paise + cgst_paise + sgst_paise"
            " + round_off_paise",
            name="total_adds_up",
        ),
        CheckConstraint("discount_paise BETWEEN 0 AND subtotal_paise", name="discount_range"),
    )

    table_session_id: Mapped[uuid.UUID]
    diner_session_id: Mapped[uuid.UUID]
    cart_id: Mapped[uuid.UUID]
    cart_version: Mapped[int]
    number: Mapped[int]
    round: Mapped[int]
    state: Mapped[str] = mapped_column(server_default="awaiting_staff")
    close_reason: Mapped[str | None]
    flags: Mapped[list[str]] = mapped_column(server_default=text("'{}'"))
    item_count: Mapped[int]
    subtotal_paise: Mapped[int]
    discount_paise: Mapped[int] = mapped_column(server_default="0")
    # A copy of the offer's name, like the copies of dish names.
    offer_name_en: Mapped[str | None]
    offer_name_hi: Mapped[str | None]
    cgst_paise: Mapped[int]
    sgst_paise: Mapped[int]
    round_off_paise: Mapped[int]
    total_paise: Mapped[int]
    submitted_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    acknowledged_at: Mapped[datetime | None]
    state_changed_at: Mapped[datetime] = mapped_column(server_default=func.now())


class OrderLine(TenantMixin, Base):
    """Names and prices are copies from the moment of ordering. Later menu changes never
    reach them."""

    __tablename__ = "order_items"
    __table_args__ = (
        tenant_fk("order_id", "orders"),
        tenant_fk("menu_item_id", "menu_items"),
        Index(None, "tenant_id", "order_id", "position"),
        Index(None, "tenant_id", "menu_item_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("line_total_paise = unit_price_paise * quantity", name="line_adds_up"),
    )

    order_id: Mapped[uuid.UUID]
    menu_item_id: Mapped[uuid.UUID]
    position: Mapped[int]
    name_en: Mapped[str]
    name_hi: Mapped[str]
    diet: Mapped[str]
    options: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    unit_price_paise: Mapped[int]
    quantity: Mapped[int]
    line_total_paise: Mapped[int]
    tax_rate_bp: Mapped[int]


class OrderEvent(TenantMixin, Base):
    """Append-only history of an order: who moved it, from what, to what, why."""

    __tablename__ = "order_events"
    __table_args__ = (
        tenant_fk("order_id", "orders"),
        Index(None, "tenant_id", "order_id", "at"),
    )

    order_id: Mapped[uuid.UUID]
    at: Mapped[datetime] = mapped_column(server_default=func.now())
    actor_type: Mapped[str]
    actor_id: Mapped[uuid.UUID | None]
    from_state: Mapped[str | None]
    to_state: Mapped[str]
    reason: Mapped[str | None]


class TenantCounter(Base):
    """Last numbers handed out. Updating the row locks it until commit, so numbers become
    visible in order and without gaps: a reader that has seen 7 can never miss 6."""

    __tablename__ = "tenant_counters"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    event_seq: Mapped[int] = mapped_column(BigInteger, server_default="0")
    order_number: Mapped[int] = mapped_column(server_default="0")


class StreamEvent(Base):
    """What live screens are told: "this changed", never the data itself."""

    __tablename__ = "stream_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "table_session_id"],
            ["table_sessions.tenant_id", "table_sessions.id"],
            ondelete="CASCADE",
        ),
        Index(None, "tenant_id", "table_session_id"),
        Index(None, "tenant_id", "at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    kind: Mapped[str]
    order_id: Mapped[uuid.UUID | None]
    # Empty: not about one table. Diners are sent only their own visit and menu changes.
    table_session_id: Mapped[uuid.UUID | None]
    at: Mapped[datetime] = mapped_column(server_default=func.now())


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"

    name: Mapped[str] = mapped_column(primary_key=True)
    beat_at: Mapped[datetime]


class Offer(TenantMixin, CreatedMixin, Base):
    """Made by the owner. Code decides whether it applies; the assistant can only name it."""

    __tablename__ = "offers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        tenant_fk("category_id", "menu_categories", ondelete=None),
        Index(None, "tenant_id", "category_id"),
        CheckConstraint("(percent_bp IS NULL) <> (amount_paise IS NULL)", name="percent_or_amount"),
        CheckConstraint("percent_bp BETWEEN 1 AND 10000", name="percent_range"),
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        CheckConstraint("max_discount_paise > 0", name="max_positive"),
        CheckConstraint("min_subtotal_paise >= 0", name="minimum_not_negative"),
        CheckConstraint("ends_at > starts_at", name="ends_after_start"),
    )

    name_en: Mapped[str]
    name_hi: Mapped[str]
    percent_bp: Mapped[int | None]
    amount_paise: Mapped[int | None]
    max_discount_paise: Mapped[int | None]
    min_subtotal_paise: Mapped[int] = mapped_column(server_default="0")
    # Only dishes of this category count. Empty: the whole cart.
    category_id: Mapped[uuid.UUID | None]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class Policy(TenantMixin, Base):
    """Opening hours, parking, allergen notice: what the assistant may say about the place."""

    __tablename__ = "policies"
    __table_args__ = (UniqueConstraint("tenant_id", "id"), Index(None, "tenant_id", "position"))

    position: Mapped[int] = mapped_column(server_default="0")
    title_en: Mapped[str]
    title_hi: Mapped[str]
    body_en: Mapped[str]
    body_hi: Mapped[str]


class MenuEmbedding(Base):
    """One vector per dish, and what it was made from. A changed text or a changed model
    makes the row stale, and the worker makes it again."""

    __tablename__ = "menu_embeddings"
    __table_args__ = (tenant_fk("menu_item_id", "menu_items"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    menu_item_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    model: Mapped[str]
    size: Mapped[int]
    text_hash: Mapped[bytes]
    vector: Mapped[Any] = mapped_column(Vector())


class Conversation(TenantMixin, CreatedMixin, Base):
    """One phone's chat during one visit. Owns the random thread ID that LangGraph uses."""

    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("tenant_id", "diner_session_id"),
        tenant_fk("diner_session_id", "diner_sessions"),
        tenant_fk("table_session_id", "table_sessions"),
        Index(None, "tenant_id", "table_session_id"),
    )

    diner_session_id: Mapped[uuid.UUID]
    table_session_id: Mapped[uuid.UUID]
    thread_id: Mapped[uuid.UUID] = mapped_column(
        unique=True, default=uuid.uuid4, server_default=text("gen_random_uuid()")
    )
    event_seq: Mapped[int] = mapped_column(server_default="0")
    # Set while a turn is being worked on, so there is never a second one beside it.
    busy_until: Mapped[datetime | None]


class ChatTurn(TenantMixin, CreatedMixin, Base):
    """One message from a diner, and how it was answered."""

    __tablename__ = "chat_turns"
    __table_args__ = (
        tenant_fk("conversation_id", "conversations"),
        UniqueConstraint("tenant_id", "conversation_id", "number"),
        Index(
            "ix_chat_turns_open",
            "tenant_id",
            "created_at",
            postgresql_where=text("state IN ('queued','running')"),
        ),
        CheckConstraint("state IN ('queued','running','done','failed')", name="state_known"),
    )

    conversation_id: Mapped[uuid.UUID]
    number: Mapped[int]
    message: Mapped[str]
    lang: Mapped[str]
    state: Mapped[str] = mapped_column(server_default="queued")
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    # Which model and prompt produced this, what it did, what it cost.
    skill: Mapped[str | None]
    error: Mapped[str | None]
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    input_tokens: Mapped[int] = mapped_column(server_default="0")
    output_tokens: Mapped[int] = mapped_column(server_default="0")
    cost_nano_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")


class ChatEvent(Base):
    """Everything the chat screen shows, in order. The screen is a replay of these rows, so
    a dropped connection continues where it stopped."""

    __tablename__ = "chat_events"
    __table_args__ = (tenant_fk("conversation_id", "conversations"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    kind: Mapped[str]
    data: Mapped[dict[str, Any]]
    at: Mapped[datetime] = mapped_column(server_default=func.now())


class AiSpend(Base):
    """Money spent on the model, per restaurant and day (UTC). One US dollar is 10^9."""

    __tablename__ = "ai_spend"

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    spent_nano_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    # Set aside for calls that are running. A crash leaves it here, so it counts as spent.
    held_nano_usd: Mapped[int] = mapped_column(BigInteger, server_default="0")
    calls: Mapped[int] = mapped_column(server_default="0")


class Ticket(TenantMixin, CreatedMixin, Base):
    """Something a person has to deal with."""

    __tablename__ = "tickets"
    __table_args__ = (
        tenant_fk("table_session_id", "table_sessions"),
        tenant_fk("diner_session_id", "diner_sessions"),
        Index(None, "tenant_id", "table_session_id"),
        Index(None, "tenant_id", "diner_session_id"),
        Index(
            "uq_tickets_one_open",
            "tenant_id",
            "diner_session_id",
            "kind",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
        CheckConstraint("kind IN ('person','complaint','refund')", name="kind_known"),
    )

    table_session_id: Mapped[uuid.UUID]
    diner_session_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    # The diner's own words, cut to a length. Shown to staff as plain text.
    message: Mapped[str] = mapped_column(server_default="")
    closed_at: Mapped[datetime | None]
    closed_by: Mapped[uuid.UUID | None]


class Approval(TenantMixin, CreatedMixin, Base):
    """An action that waits for a person's yes. This row decides what may happen; the saved
    thread only waits. `args` are exactly what is carried out."""

    __tablename__ = "approvals"
    __table_args__ = (
        tenant_fk("table_session_id", "table_sessions"),
        tenant_fk("diner_session_id", "diner_sessions"),
        tenant_fk("order_id", "orders"),
        Index(None, "tenant_id", "diner_session_id"),
        Index(None, "tenant_id", "order_id"),
        Index(
            "uq_approvals_one_open",
            "tenant_id",
            "table_session_id",
            "action",
            "order_id",
            unique=True,
            postgresql_nulls_not_distinct=True,
            postgresql_where=text("status IN ('pending','approved')"),
        ),
        Index(
            "ix_approvals_unfinished",
            "tenant_id",
            "expires_at",
            postgresql_where=text("finished_at IS NULL"),
        ),
        CheckConstraint("action IN ('cancel_accepted_order','give_item')", name="action_known"),
        CheckConstraint(
            "status IN ('pending','approved','executed','rejected','expired','stopped')",
            name="status_known",
        ),
        CheckConstraint("source IN ('tap','assistant')", name="source_known"),
        CheckConstraint(
            "(status IN ('approved','executed','rejected')) <= (decided_by IS NOT NULL)",
            name="decided_by_someone",
        ),
    )

    table_session_id: Mapped[uuid.UUID]
    diner_session_id: Mapped[uuid.UUID]
    order_id: Mapped[uuid.UUID | None]
    action: Mapped[str]
    args: Mapped[dict[str, Any]]
    args_hash: Mapped[bytes]
    reason: Mapped[str] = mapped_column(server_default="")
    source: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="pending")
    expires_at: Mapped[datetime]
    decided_at: Mapped[datetime | None]
    decided_by: Mapped[uuid.UUID | None]
    # Why an approved action was not carried out.
    outcome: Mapped[str | None]
    # When the guest was told how it ended.
    finished_at: Mapped[datetime | None]
    # LangGraph's thread. Empty once its memory has been deleted.
    thread_id: Mapped[uuid.UUID | None] = mapped_column(unique=True)
    # Set while a process works on it.
    busy_until: Mapped[datetime | None]


class Booking(TenantMixin, CreatedMixin, Base):
    """A table for later. Name and number are encrypted by the app (`private.py`)."""

    __tablename__ = "bookings"
    __table_args__ = (
        UniqueConstraint("token_hash"),
        tenant_fk("dining_table_id", "dining_tables"),
        Index(None, "tenant_id", "dining_table_id"),
        Index(None, "tenant_id", "starts_at"),
        Index(None, "tenant_id", "phone_hash"),
        # The database's own guarantee that a table is not promised twice.
        ExcludeConstraint(
            ("tenant_id", "="),
            ("dining_table_id", "="),
            (text("tstzrange(starts_at, ends_at)"), "&&"),
            using="gist",
            where=text("status IN ('requested','confirmed') AND dining_table_id IS NOT NULL"),
            name="no_double_booking",
        ),
        CheckConstraint("ends_at > starts_at", name="ends_after_start"),
        CheckConstraint("party_size BETWEEN 1 AND 50", name="party_range"),
        CheckConstraint(
            "status IN ('requested','confirmed','declined','cancelled','expired')",
            name="status_known",
        ),
    )

    # Empty: a party too large for one table, which staff arrange themselves.
    dining_table_id: Mapped[uuid.UUID | None]
    party_size: Mapped[int]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(server_default="requested")
    name_sealed: Mapped[bytes]
    phone_sealed: Mapped[bytes]
    phone_hash: Mapped[bytes]
    # SHA-256 of the secret in the guest's own link.
    token_hash: Mapped[bytes]
    lang: Mapped[str] = mapped_column(server_default="en")
    decided_at: Mapped[datetime | None]
    decided_by: Mapped[uuid.UUID | None]


class Customer(TenantMixin, CreatedMixin, Base):
    """A phone whose owner asked to be remembered. Without that consent there is no row.

    Nobody has checked that a number belongs to the guest, so it never joins two phones and
    never shows one guest another's visits.
    """

    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        UniqueConstraint("token_hash"),
        Index(None, "tenant_id", "phone_hash"),
        Index(None, "tenant_id", "last_visit_at"),
        # A number is only held to send offers, so without that consent there is none.
        CheckConstraint("messages OR phone_sealed IS NULL", name="number_needs_consent"),
        CheckConstraint("diet IS NULL OR diet = 'veg'", name="diet_known"),
    )

    token_hash: Mapped[bytes]
    name_sealed: Mapped[bytes | None]
    phone_sealed: Mapped[bytes | None]
    # Stays after the guest has said no to messages, so that the no counts for the number.
    phone_hash: Mapped[bytes | None]
    messages: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    diet: Mapped[str | None]
    lang: Mapped[str] = mapped_column(server_default="en")
    # The owner's own words about the guest.
    notes_sealed: Mapped[bytes | None]
    last_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # Worked out by the worker, see `segments.py`.
    visits: Mapped[int] = mapped_column(server_default="0")
    spent_paise: Mapped[int] = mapped_column(BigInteger, server_default="0")
    last_visit_at: Mapped[datetime | None]
    segments: Mapped[list[str]] = mapped_column(server_default=text("'{}'"))


class Consent(TenantMixin, Base):
    """Every yes and every no, in order. Rows are added, never changed."""

    __tablename__ = "consents"
    __table_args__ = (
        tenant_fk("customer_id", "customers"),
        Index(None, "tenant_id", "customer_id"),
        CheckConstraint("purpose IN ('remember','messages')", name="purpose_known"),
    )

    customer_id: Mapped[uuid.UUID]
    at: Mapped[datetime] = mapped_column(server_default=func.now())
    purpose: Mapped[str]
    granted: Mapped[bool]
    # Which wording the guest saw, and in which language.
    wording: Mapped[int]
    lang: Mapped[str]


class MessageDraft(TenantMixin, CreatedMixin, Base):
    """A text for the owner to copy. Nothing in this app sends it."""

    __tablename__ = "message_drafts"
    __table_args__ = (
        tenant_fk("offer_id", "offers", ondelete="SET NULL (offer_id)"),
        Index(None, "tenant_id", "created_at"),
        Index(None, "tenant_id", "offer_id"),
        CheckConstraint("segment IN ('new','regular','lapsed','high_value')", name="segment_known"),
        CheckConstraint("source IN ('template','assistant')", name="source_known"),
    )

    segment: Mapped[str]
    offer_id: Mapped[uuid.UUID | None]
    body_en: Mapped[str]
    body_hi: Mapped[str]
    source: Mapped[str]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
