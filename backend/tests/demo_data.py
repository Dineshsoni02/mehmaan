"""Fills the made-up restaurant of the local demo: three months of orders and eight guests, so
that the reports are not empty. Online bookings are turned on. Does nothing a second time.

    uv run python tests/demo_data.py
"""

from __future__ import annotations

import os

from sqlalchemy import create_engine, select

from app.config import Settings, sqlalchemy_url
from app.models import DiningTable, MenuItem
from app.seed import find_tenant, set_tenant
from history import history
from restaurant import Restaurant


def main() -> None:
    settings = Settings()
    engine = create_engine(sqlalchemy_url(os.environ["OWNER_DATABASE_URL"]))
    with engine.begin() as conn:
        tenant_id = find_tenant(conn, settings.demo_restaurant)
        if tenant_id is None:
            raise SystemExit("The demo restaurant does not exist yet.")
        set_tenant(conn, tenant_id)
        tables = {r.label: r.id for r in conn.execute(select(DiningTable.label, DiningTable.id))}
        items = {r.name_en: r.id for r in conn.execute(select(MenuItem.name_en, MenuItem.id))}
    rest = Restaurant(engine, "", settings, tenant_id, settings.demo_restaurant, tables, items)
    if rest.sql("SELECT 1 FROM customers LIMIT 1"):
        print("sample data: already there, nothing changed")
        return
    history(rest, settings)
    rest.sql("UPDATE tenants SET bookings_enabled = true WHERE id = :id", id=tenant_id)
    print("sample data: three months of made-up orders and eight made-up guests")


if __name__ == "__main__":
    main()
