from __future__ import annotations

import uuid

from sqlalchemy import create_engine, func, select

from app.config import sqlalchemy_url
from app.models import MenuItem
from app.seed import create_tenant, seed_menu, set_tenant
from app.seed_data import ALLERGENS, MENU


def test_seed_menu_is_complete_in_both_scripts() -> None:
    items = [item for category in MENU for item in category.items]
    assert 38 <= len(items) <= 45
    for item in items:
        assert item.en
        assert item.roman
        assert any("\u0900" <= ch <= "\u097f" for ch in item.hi), item.en
        assert item.price % 100 == 0
        assert set(item.allergens or ()) <= set(ALLERGENS)
    unknown = [item.en for item in items if item.allergens is None]
    assert unknown, "some allergen fields must be empty on purpose"


def test_seed_runs_as_the_owner_role_under_forced_row_security(db_env: dict[str, str]) -> None:
    engine = create_engine(sqlalchemy_url(db_env["OWNER_DATABASE_URL"]))
    with engine.connect() as conn, conn.begin() as tx:
        tenant = create_tenant(conn, f"t-{uuid.uuid4().hex[:8]}")
        seed_menu(conn, tenant)
        count = select(func.count()).select_from(MenuItem)
        assert conn.execute(count).scalar_one() == sum(len(c.items) for c in MENU)
        set_tenant(conn, uuid.uuid4())
        assert conn.execute(count).scalar_one() == 0, "FORCE must bind the owner as well"
        tx.rollback()
    engine.dispose()
