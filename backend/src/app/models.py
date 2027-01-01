"""Tables. Money is integer paise, time is UTC (timestamptz).

Every tenant table uses `tenant_fk`: the foreign key includes tenant_id, so a row
can never point at another tenant's row. (Postgres foreign key checks ignore
row-level security, so a plain key would allow it.)
"""

from __future__ import annotations

import uuid
from datetime import datetime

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
