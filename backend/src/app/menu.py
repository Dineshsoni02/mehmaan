"""Reading the menu."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MenuCategory, MenuItem, MenuOption, MenuOptionGroup

LOW_STOCK = 5
Diet = Literal["veg", "vegan", "egg", "non_veg"]


class OptionOut(BaseModel):
    id: uuid.UUID
    name_en: str
    name_hi: str
    price_delta_paise: int
    in_stock: bool


class OptionGroupOut(BaseModel):
    id: uuid.UUID
    name_en: str
    name_hi: str
    min_select: int
    max_select: int
    options: list[OptionOut]


class ItemOut(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID
    name_en: str
    name_hi: str
    name_roman: str
    description_en: str
    description_hi: str
    price_paise: int
    diet: str
    spice: int
    allergens: list[str] | None
    art: str
    available: bool
    # Only when few are left, so the screen can say so.
    portions_left: int | None
    option_groups: list[OptionGroupOut]


class CategoryOut(BaseModel):
    id: uuid.UUID
    name_en: str
    name_hi: str


class MenuOut(BaseModel):
    categories: list[CategoryOut]
    items: list[ItemOut]


class StaffItemOut(ItemOut):
    tax_rate_bp: int
    in_stock: bool
    stock_count: int | None
    archived: bool


class StaffMenuOut(BaseModel):
    categories: list[CategoryOut]
    items: list[StaffItemOut]


def is_available(item: MenuItem) -> bool:
    return item.in_stock and not item.archived and item.stock_count != 0


async def load_groups(
    db: AsyncSession, tenant_id: uuid.UUID, item_ids: list[uuid.UUID] | None = None
) -> dict[uuid.UUID, list[OptionGroupOut]]:
    groups_q = select(MenuOptionGroup).where(MenuOptionGroup.tenant_id == tenant_id)
    if item_ids is not None:
        groups_q = groups_q.where(MenuOptionGroup.menu_item_id.in_(item_ids))
    groups = (await db.scalars(groups_q.order_by(MenuOptionGroup.position))).all()
    options_q = select(MenuOption).where(
        MenuOption.tenant_id == tenant_id, MenuOption.group_id.in_([g.id for g in groups])
    )
    options: dict[uuid.UUID, list[OptionOut]] = {}
    for o in (await db.scalars(options_q.order_by(MenuOption.position))).all():
        options.setdefault(o.group_id, []).append(
            OptionOut(
                id=o.id,
                name_en=o.name_en,
                name_hi=o.name_hi,
                price_delta_paise=o.price_delta_paise,
                in_stock=o.in_stock,
            )
        )
    result: dict[uuid.UUID, list[OptionGroupOut]] = {}
    for g in groups:
        result.setdefault(g.menu_item_id, []).append(
            OptionGroupOut(
                id=g.id,
                name_en=g.name_en,
                name_hi=g.name_hi,
                min_select=g.min_select,
                max_select=g.max_select,
                options=options.get(g.id, []),
            )
        )
    return result


async def _categories(db: AsyncSession, tenant_id: uuid.UUID) -> list[CategoryOut]:
    rows = await db.scalars(
        select(MenuCategory)
        .where(MenuCategory.tenant_id == tenant_id)
        .order_by(MenuCategory.position, MenuCategory.name_en)
    )
    return [CategoryOut(id=c.id, name_en=c.name_en, name_hi=c.name_hi) for c in rows]


def staff_item(item: MenuItem, groups: list[OptionGroupOut]) -> StaffItemOut:
    low = item.stock_count is not None and 0 < item.stock_count <= LOW_STOCK
    return StaffItemOut(
        id=item.id,
        category_id=item.category_id,
        name_en=item.name_en,
        name_hi=item.name_hi,
        name_roman=item.name_roman,
        description_en=item.description_en,
        description_hi=item.description_hi,
        price_paise=item.price_paise,
        diet=item.diet,
        spice=item.spice,
        allergens=item.allergens,
        art=item.art,
        available=is_available(item),
        portions_left=item.stock_count if low else None,
        option_groups=groups,
        tax_rate_bp=item.tax_rate_bp,
        in_stock=item.in_stock,
        stock_count=item.stock_count,
        archived=item.archived,
    )


async def load_menu(db: AsyncSession, tenant_id: uuid.UUID) -> StaffMenuOut:
    items = await db.scalars(
        select(MenuItem)
        .where(MenuItem.tenant_id == tenant_id)
        .order_by(MenuItem.position, MenuItem.name_en)
    )
    groups = await load_groups(db, tenant_id)
    return StaffMenuOut(
        categories=await _categories(db, tenant_id),
        items=[staff_item(i, groups.get(i.id, [])) for i in items],
    )


async def load_diner_menu(db: AsyncSession, tenant_id: uuid.UUID) -> MenuOut:
    full = await load_menu(db, tenant_id)
    fields = set(ItemOut.model_fields)
    return MenuOut(
        categories=full.categories,
        items=[ItemOut(**i.model_dump(include=fields)) for i in full.items if not i.archived],
    )
