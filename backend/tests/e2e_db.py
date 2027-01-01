"""Database helper for the browser tests.

`prepare` makes a fresh database. `restaurant` adds one restaurant and prints what a
test needs to use it, as JSON. Only ever touches the browser tests' own database.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

from sqlalchemy import create_engine, text

from app.config import Settings, sqlalchemy_url
from app.seed import set_tenant
from databases import alembic, drop_and_create, with_db
from history import history
from restaurant import PASSWORD, Restaurant, make_offer

E2E_DB = "mehmaan_test_e2e"


def prepare() -> None:
    result = alembic(drop_and_create(E2E_DB), "upgrade", "head")
    if result.returncode:
        raise SystemExit(result.stderr)


def restaurant(changes: dict[str, object]) -> None:
    """`changes`: columns of `tenants` to set, such as a short accept timeout. And `offer`:
    the values of an offer that runs now. And `history`: true for three made-up months."""
    offer: Any = changes.pop("offer", None)
    past = changes.pop("history", False)
    owner = with_db(os.environ["OWNER_DATABASE_URL"], E2E_DB)
    settings = Settings()
    engine = create_engine(sqlalchemy_url(owner))
    r = Restaurant.create(engine, "", settings)
    with engine.begin() as conn:
        set_tenant(conn, r.tenant_id)
        for column, value in changes.items():
            assert column.isidentifier()
            conn.execute(
                text(f"UPDATE tenants SET {column} = :v WHERE id = :id"),
                {"v": value, "id": r.tenant_id},
            )
    if offer:
        make_offer(r, **offer)
    if past:
        history(r, Settings(database_url=with_db(os.environ["DATABASE_URL"], E2E_DB)))
    links = {label: f"/t/{r.token(label)}" for label in r.tables}
    print(
        json.dumps(
            {
                "slug": r.slug,
                "password": PASSWORD,
                "links": links,
                "items": {k: str(v) for k, v in r.items.items()},
            }
        )
    )


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        prepare()
    else:
        restaurant(json.loads(sys.argv[2]) if len(sys.argv) > 2 else {})
