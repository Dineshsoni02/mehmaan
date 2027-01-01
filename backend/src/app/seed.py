"""Create a restaurant from `seed_data`. Runs as the table owner, which is not a
superuser, so FORCE ROW LEVEL SECURITY applies here too and the tenant must be set."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import Connection, insert, select, text, update

from app.models import (
    DiningTable,
    MenuCategory,
    MenuItem,
    MenuOption,
    MenuOptionGroup,
    Offer,
    Policy,
    StaffUser,
    Tenant,
    TenantCounter,
    TenantDirectory,
)
from app.security import hash_password
from app.seed_data import MENU, POLICIES, RESTAURANT_EN, RESTAURANT_HI, TABLES, Category


def set_tenant(conn: Connection, tenant_id: uuid.UUID) -> None:
    conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})


def find_tenant(conn: Connection, slug: str) -> uuid.UUID | None:
    return conn.execute(
        select(TenantDirectory.tenant_id).where(TenantDirectory.slug == slug)
    ).scalar_one_or_none()


def create_tenant(
    conn: Connection, slug: str, *, name_en: str = RESTAURANT_EN, name_hi: str = RESTAURANT_HI
) -> uuid.UUID:
    tenant_id = uuid.uuid4()
    set_tenant(conn, tenant_id)
    conn.execute(insert(Tenant).values(id=tenant_id, slug=slug, name_en=name_en, name_hi=name_hi))
    conn.execute(insert(TenantDirectory).values(slug=slug, tenant_id=tenant_id))
    conn.execute(insert(TenantCounter).values(tenant_id=tenant_id))
    return tenant_id


def seed_menu(conn: Connection, tenant_id: uuid.UUID, menu: tuple[Category, ...] = MENU) -> None:
    set_tenant(conn, tenant_id)
    for c_pos, category in enumerate(menu):
        category_id = uuid.uuid4()
        conn.execute(
            insert(MenuCategory).values(
                id=category_id,
                tenant_id=tenant_id,
                name_en=category.en,
                name_hi=category.hi,
                position=c_pos,
            )
        )
        for i_pos, item in enumerate(category.items):
            item_id = uuid.uuid4()
            conn.execute(
                insert(MenuItem).values(
                    id=item_id,
                    tenant_id=tenant_id,
                    category_id=category_id,
                    position=i_pos,
                    name_en=item.en,
                    name_hi=item.hi,
                    name_roman=item.roman,
                    description_en=item.desc_en,
                    description_hi=item.desc_hi,
                    price_paise=item.price,
                    diet=item.diet,
                    spice=item.spice,
                    allergens=None if item.allergens is None else list(item.allergens),
                    art=item.art,
                    stock_count=item.stock_count,
                )
            )
            for g_pos, group in enumerate(item.groups):
                group_id = uuid.uuid4()
                conn.execute(
                    insert(MenuOptionGroup).values(
                        id=group_id,
                        tenant_id=tenant_id,
                        menu_item_id=item_id,
                        position=g_pos,
                        name_en=group.en,
                        name_hi=group.hi,
                        min_select=group.min_select,
                        max_select=group.max_select,
                    )
                )
                conn.execute(
                    insert(MenuOption),
                    [
                        {
                            "id": uuid.uuid4(),
                            "tenant_id": tenant_id,
                            "group_id": group_id,
                            "position": o_pos,
                            "name_en": option.en,
                            "name_hi": option.hi,
                            "price_delta_paise": option.delta,
                        }
                        for o_pos, option in enumerate(group.options)
                    ],
                )


def seed_policies(conn: Connection, tenant_id: uuid.UUID) -> None:
    set_tenant(conn, tenant_id)
    conn.execute(
        insert(Policy),
        [
            {
                "tenant_id": tenant_id,
                "position": n,
                "title_en": p.en,
                "title_hi": p.hi,
                "body_en": p.body_en,
                "body_hi": p.body_hi,
            }
            for n, p in enumerate(POLICIES)
        ],
    )


def seed_offers(conn: Connection, tenant_id: uuid.UUID) -> None:
    """Two offers for the demo: one for the whole cart, one for a single category."""
    set_tenant(conn, tenant_id)
    sweets = conn.scalar(
        select(MenuCategory.id).where(
            MenuCategory.tenant_id == tenant_id, MenuCategory.name_en == "Sweets and drinks"
        )
    )
    now = datetime.now(UTC)
    shared = {"tenant_id": tenant_id, "starts_at": now, "ends_at": now + timedelta(days=365)}
    conn.execute(
        insert(Offer),
        [
            {
                **shared,
                "name_en": "10% off from ₹600",
                "name_hi": "₹600 से ऊपर 10% की छूट",
                "percent_bp": 1000,
                "max_discount_paise": 20000,
                "min_subtotal_paise": 60000,
                "category_id": None,
            },
            {
                **shared,
                "name_en": "A fifth off sweets and drinks",
                "name_hi": "मीठे और पेय पर 20% की छूट",
                "percent_bp": 2000,
                "max_discount_paise": None,
                "min_subtotal_paise": 0,
                "category_id": sweets,
            },
        ],
    )


def seed_services(conn: Connection, tenant_id: uuid.UUID) -> None:
    """Switches on what a new restaurant has off: bookings, and a dish as an apology."""
    set_tenant(conn, tenant_id)
    conn.execute(
        update(Tenant)
        .where(Tenant.id == tenant_id)
        .values(bookings_enabled=True, goodwill_limit_paise=25000)
    )


def seed_tables(conn: Connection, tenant_id: uuid.UUID) -> dict[str, uuid.UUID]:
    set_tenant(conn, tenant_id)
    ids = {label: uuid.uuid4() for label in TABLES}
    conn.execute(
        insert(DiningTable),
        [{"id": i, "tenant_id": tenant_id, "label": label} for label, i in ids.items()],
    )
    return ids


def create_staff(
    conn: Connection,
    tenant_id: uuid.UUID,
    *,
    username: str,
    display_name: str,
    role: str,
    password: str,
) -> uuid.UUID:
    set_tenant(conn, tenant_id)
    user_id = uuid.uuid4()
    conn.execute(
        insert(StaffUser).values(
            id=user_id,
            tenant_id=tenant_id,
            username=username.lower(),
            display_name=display_name,
            role=role,
            password_hash=hash_password(password),
        )
    )
    return user_id
