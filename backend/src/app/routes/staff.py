"""Staff sign-in, menu and tables."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import segno
from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import Settings
from app.deps import (
    STAFF_COOKIE,
    DbDep,
    LimiterDep,
    SettingsDep,
    StaffCtx,
    StaffTx,
    client_ip,
)
from app.errors import AppError, not_found
from app.events import emit
from app.menu import (
    CategoryOut,
    Diet,
    StaffItemOut,
    StaffMenuOut,
    load_groups,
    load_menu,
    staff_item,
)
from app.models import (
    AuditLog,
    DiningTable,
    MenuCategory,
    MenuItem,
    StaffSession,
    StaffUser,
    Tenant,
    TenantDirectory,
)
from app.security import CookieToken, TableToken, verify_password
from app.seed_data import ALLERGENS

router = APIRouter(prefix="/api/staff", tags=["staff"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
MAX_PRICE_PAISE = 10_000_000


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Sign in ---------------------------------------------------------------


class LoginIn(Strict):
    restaurant: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]
    username: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=60)]
    password: str = Field(max_length=200)


class MeOut(BaseModel):
    username: str
    display_name: str
    role: str
    restaurant_en: str
    restaurant_hi: str
    slug: str  # for the booking link
    timezone: str
    session_expires_at: datetime


@router.post("/login")
async def login(
    body: LoginIn,
    request: Request,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    limiter: LimiterDep,
) -> MeOut:
    limiter.check(f"login-ip:{client_ip(request)}", settings.rate_login_ip_per_min)
    # People type the name on the door, "Imli Lantern", as readily as the code "imli-lantern".
    slug = "-".join(body.restaurant.lower().split())
    limiter.check(f"login-user:{slug}:{body.username}", settings.rate_login_user_per_min)
    # One message for every kind of failure: it must not say which part was wrong.
    failed = AppError(401, "login_failed", "That sign-in did not work.")
    async with db.no_tenant_tx() as s:
        tenant_id = await s.scalar(
            select(TenantDirectory.tenant_id).where(TenantDirectory.slug == slug)
        )
    if tenant_id is None:
        await verify_password(None, body.password)
        raise failed
    async with db.tenant_tx(tenant_id) as s:
        user = await s.scalar(
            select(StaffUser).where(
                StaffUser.tenant_id == tenant_id,
                StaffUser.username == body.username,
                StaffUser.active,
            )
        )
    # Hashing is slow on purpose, so no transaction is held open while it runs.
    if not await verify_password(user.password_hash if user else None, body.password) or not user:
        raise failed
    async with db.tenant_tx(tenant_id) as s:
        cookie = CookieToken.new(tenant_id)
        lifetime = timedelta(hours=settings.staff_session_hours)
        session = StaffSession(
            tenant_id=tenant_id,
            staff_user_id=user.id,
            token_hash=cookie.hash,
            expires_at=datetime.now(UTC) + lifetime,
        )
        s.add(session)
        s.add(
            AuditLog(
                tenant_id=tenant_id,
                actor_type="staff",
                actor_id=user.id,
                action="staff.login",
                subject_type="staff_user",
                subject_id=user.id,
                detail={},
            )
        )
        tenant = await s.get_one(Tenant, tenant_id)
        result = me_out(user, tenant, session)
    response.set_cookie(
        STAFF_COOKIE,
        cookie.value,
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return result


def me_out(user: StaffUser, tenant: Tenant, session: StaffSession) -> MeOut:
    return MeOut(
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        restaurant_en=tenant.name_en,
        restaurant_hi=tenant.name_hi or tenant.name_en,
        slug=tenant.slug,
        timezone=tenant.timezone,
        session_expires_at=session.expires_at,
    )


@router.post("/logout")
async def logout(tx: StaffTx) -> JSONResponse:
    tx.session.revoked_at = datetime.now(UTC)
    tx.audit("staff.logout", "staff_user", tx.user.id)
    response = await tx.reply({"ok": True})
    response.delete_cookie(STAFF_COOKIE, path="/")
    return response


@router.get("/me")
async def me(tx: StaffTx) -> MeOut:
    return me_out(tx.user, await tx.db.get_one(Tenant, tx.tenant_id), tx.session)


# --- Menu ------------------------------------------------------------------


class CategoryIn(Strict):
    name_en: Name
    name_hi: Name


class ItemIn(Strict):
    category_id: uuid.UUID
    name_en: Name
    name_hi: Name
    name_roman: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""
    description_en: Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)] = ""
    description_hi: Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)] = ""
    # strict: a float or "12.50" is refused instead of being rounded.
    price_paise: int = Field(ge=0, le=MAX_PRICE_PAISE, strict=True)
    tax_rate_bp: int = Field(default=500, ge=0, le=10_000, strict=True)
    diet: Diet
    spice: int = Field(default=0, ge=0, le=3)
    # Leave out or null: not known. Empty list: none of the listed allergens.
    allergens: list[str] | None = None
    art: str = Field(default="", max_length=60, pattern=r"^([a-z]+:#[0-9a-f]{6}:#[0-9a-f]{6})?$")
    archived: bool = False

    @field_validator("allergens")
    @classmethod
    def _known(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if unknown := set(value) - set(ALLERGENS):
            raise ValueError(f"unknown allergens: {sorted(unknown)}")
        return [a for a in ALLERGENS if a in value]


class StockIn(Strict):
    in_stock: bool
    stock_count: int | None = Field(default=None, ge=0, le=10_000, strict=True)


@router.get("/menu")
async def staff_menu(tx: StaffTx) -> StaffMenuOut:
    return await load_menu(tx.db, tx.tenant_id)


@router.post("/menu/categories", status_code=201)
async def create_category(body: CategoryIn, tx: StaffTx) -> JSONResponse:
    tx.require_owner()
    last = await tx.db.scalar(
        select(func.max(MenuCategory.position)).where(MenuCategory.tenant_id == tx.tenant_id)
    )
    category = MenuCategory(
        id=uuid.uuid4(),
        tenant_id=tx.tenant_id,
        position=(last or 0) + 1,
        **body.model_dump(),
    )
    tx.db.add(category)
    tx.audit("menu.category_created", "menu_category", category.id)
    return await tx.reply(
        CategoryOut(id=category.id, name_en=category.name_en, name_hi=category.name_hi), 201
    )


async def _require_category(tx: StaffCtx, category_id: uuid.UUID) -> None:
    found = await tx.db.scalar(
        select(MenuCategory.id).where(
            MenuCategory.tenant_id == tx.tenant_id, MenuCategory.id == category_id
        )
    )
    if found is None:
        raise not_found("Category")


async def _lock_item(tx: StaffCtx, item_id: uuid.UUID) -> MenuItem:
    item = await tx.db.scalar(
        select(MenuItem)
        .where(MenuItem.tenant_id == tx.tenant_id, MenuItem.id == item_id)
        .with_for_update()
    )
    if item is None:
        raise not_found("Dish")
    return item


async def _item_out(tx: StaffCtx, item: MenuItem) -> StaffItemOut:
    groups = await load_groups(tx.db, tx.tenant_id, [item.id])
    return staff_item(item, groups.get(item.id, []))


@router.post("/menu/items", status_code=201)
async def create_item(body: ItemIn, tx: StaffTx) -> JSONResponse:
    tx.require_owner()
    await _require_category(tx, body.category_id)
    last = await tx.db.scalar(
        select(func.max(MenuItem.position)).where(
            MenuItem.tenant_id == tx.tenant_id, MenuItem.category_id == body.category_id
        )
    )
    item = MenuItem(
        id=uuid.uuid4(),
        tenant_id=tx.tenant_id,
        position=(last or 0) + 1,
        in_stock=True,
        stock_count=None,
        **body.model_dump(),
    )
    tx.db.add(item)
    await tx.db.flush()
    tx.audit("menu.item_created", "menu_item", item.id, price_paise=item.price_paise)
    await emit(tx.db, tx.tenant_id, "menu")
    return await tx.reply(await _item_out(tx, item), 201)


@router.put("/menu/items/{item_id}")
async def update_item(item_id: uuid.UUID, body: ItemIn, tx: StaffTx) -> JSONResponse:
    tx.require_owner()
    await _require_category(tx, body.category_id)
    item = await _lock_item(tx, item_id)
    changed = {}
    for name, value in body.model_dump().items():
        if getattr(item, name) != value:
            changed[name] = str(value)
            setattr(item, name, value)
    if changed:
        tx.audit("menu.item_updated", "menu_item", item.id, changed=changed)
        await emit(tx.db, tx.tenant_id, "menu")
    return await tx.reply(await _item_out(tx, item))


@router.put("/menu/items/{item_id}/stock")
async def set_stock(item_id: uuid.UUID, body: StockIn, tx: StaffTx) -> JSONResponse:
    """Any staff member: whoever sees the last portion go must be able to say so."""
    item = await _lock_item(tx, item_id)
    item.in_stock = body.in_stock
    item.stock_count = body.stock_count
    tx.audit(
        "menu.stock_set",
        "menu_item",
        item.id,
        in_stock=body.in_stock,
        stock_count=body.stock_count,
    )
    await emit(tx.db, tx.tenant_id, "menu")
    return await tx.reply(await _item_out(tx, item))


# --- Tables and QR codes ---------------------------------------------------


class TableIn(Strict):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    seats: int = Field(default=4, ge=1, le=50)


class TableEdit(TableIn):
    active: bool = True


class TableOut(BaseModel):
    id: uuid.UUID
    label: str
    seats: int
    active: bool
    code_version: int
    link: str


def _table_out(table: DiningTable, settings: Settings, expires_at: int = 0) -> TableOut:
    token = TableToken(table.tenant_id, table.id, table.code_version, expires_at)
    signed = token.sign(settings.table_token_key.get_secret_value())
    return TableOut(
        id=table.id,
        label=table.label,
        seats=table.seats,
        active=table.active,
        code_version=table.code_version,
        link=f"{settings.web_origin}/t/{signed}",
    )


async def lock_table(tx: StaffCtx, table_id: uuid.UUID) -> DiningTable:
    table = await tx.db.scalar(
        select(DiningTable)
        .where(DiningTable.tenant_id == tx.tenant_id, DiningTable.id == table_id)
        .with_for_update()
    )
    if table is None:
        raise not_found("Table")
    return table


async def _flush_label(tx: StaffCtx) -> None:
    try:
        await tx.db.flush()
    except IntegrityError as exc:
        raise AppError(409, "label_taken", "Another table already has this name.") from exc


@router.get("/tables")
async def list_tables(tx: StaffTx, settings: SettingsDep) -> list[TableOut]:
    rows = await tx.db.scalars(
        select(DiningTable)
        .where(DiningTable.tenant_id == tx.tenant_id)
        .order_by(func.length(DiningTable.label), DiningTable.label)
    )
    return [_table_out(t, settings) for t in rows]


@router.post("/tables", status_code=201)
async def create_table(body: TableIn, tx: StaffTx, settings: SettingsDep) -> JSONResponse:
    tx.require_owner()
    table = DiningTable(
        id=uuid.uuid4(), tenant_id=tx.tenant_id, code_version=1, active=True, **body.model_dump()
    )
    tx.db.add(table)
    await _flush_label(tx)
    tx.audit("table.created", "table", table.id, label=table.label)
    return await tx.reply(_table_out(table, settings), 201)


@router.put("/tables/{table_id}")
async def update_table(
    table_id: uuid.UUID, body: TableEdit, tx: StaffTx, settings: SettingsDep
) -> JSONResponse:
    tx.require_owner()
    table = await lock_table(tx, table_id)
    table.label, table.seats, table.active = body.label, body.seats, body.active
    await _flush_label(tx)
    tx.audit("table.updated", "table", table.id, **body.model_dump())
    return await tx.reply(_table_out(table, settings))


@router.post("/tables/{table_id}/rotate")
async def rotate_code(table_id: uuid.UUID, tx: StaffTx, settings: SettingsDep) -> JSONResponse:
    """Any staff member can do this: it is the answer to someone ordering from home. The
    old code stops working, and so does every phone that came in with it."""
    table = await lock_table(tx, table_id)
    table.code_version += 1
    tx.audit("table.code_rotated", "table", table.id, code_version=table.code_version)
    return await tx.reply(_table_out(table, settings))


@router.get("/tables/{table_id}/qr.svg")
async def table_qr(
    table_id: uuid.UUID,
    tx: StaffTx,
    settings: SettingsDep,
    valid_hours: Annotated[int | None, Query(ge=1, le=24 * 30)] = None,
) -> Response:
    """Printed codes do not expire (rotate them instead). `valid_hours` makes a temporary
    one, for a pop-up or a demo."""
    table = await tx.db.scalar(
        select(DiningTable).where(DiningTable.tenant_id == tx.tenant_id, DiningTable.id == table_id)
    )
    if table is None:
        raise not_found("Table")
    expires = (
        int((datetime.now(UTC) + timedelta(hours=valid_hours)).timestamp()) if valid_hours else 0
    )
    out = io.BytesIO()
    # Level Q still scans with a quarter of the code dirty or scratched.
    segno.make(_table_out(table, settings, expires).link, error="q", micro=False).save(
        out, kind="svg", scale=8, border=4, dark="#000", light="#fff", xmldecl=False
    )
    return Response(
        out.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"}
    )
