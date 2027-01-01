"""Databases that tests make and drop. Kept apart from conftest.py, which loads the whole
app: the browser tests start a process with this module for every restaurant they need."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg import sql

from app.bootstrap import bootstrap

BACKEND = Path(__file__).resolve().parent.parent
PREFIX = "mehmaan_test"
# Another name lets a second run go on at the same time, like `make mutations`.
TEST_DB = os.environ.get("MEHMAAN_TEST_DB", PREFIX)


def with_db(url: str, name: str) -> str:
    return urlunsplit(urlsplit(url)._replace(path=f"/{name}"))


def drop(name: str) -> None:
    assert name.startswith(PREFIX), "tests may only drop their own databases"
    with psycopg.connect(os.environ["ADMIN_DATABASE_URL"], autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )


def drop_and_create(name: str) -> dict[str, str]:
    """A fresh, empty database with the real roles. Returns its environment."""
    admin = os.environ["ADMIN_DATABASE_URL"]
    drop(name)
    env = {
        "ADMIN_DATABASE_URL": admin,
        "OWNER_DATABASE_URL": with_db(os.environ["OWNER_DATABASE_URL"], name),
        "DATABASE_URL": with_db(os.environ["DATABASE_URL"], name),
    }
    bootstrap(env["ADMIN_DATABASE_URL"], env["OWNER_DATABASE_URL"], env["DATABASE_URL"])
    return env


def alembic(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=False,
    )
