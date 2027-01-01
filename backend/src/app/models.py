"""Tables. Money is integer paise, time is UTC (timestamptz).

Every tenant table uses `tenant_fk`: the foreign key includes tenant_id, so a row
can never point at another tenant's row. (Postgres foreign key checks ignore
row-level security, so a plain key would allow it.)
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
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
        Index(None, "tenant_id", "table_session_id"),
    )

    table_session_id: Mapped[uuid.UUID]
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
