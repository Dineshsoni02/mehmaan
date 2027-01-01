"""Create the two database roles and the database. Runs as a superuser, once.

Kept apart from the migrations because a managed Postgres usually does this step
in its own console, and because nothing else should ever hold superuser rights.
"""

from __future__ import annotations

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from app.rls import APP_ROLE

OWNER_ROLE = "mehmaan_owner"


def bootstrap(admin_url: str, owner_url: str, app_url: str) -> None:
    owner = conninfo_to_dict(owner_url)
    app = conninfo_to_dict(app_url)
    if owner["user"] != OWNER_ROLE or app["user"] != APP_ROLE:
        raise SystemExit(f"Expected roles {OWNER_ROLE} and {APP_ROLE} in the database URLs")
    if owner["dbname"] != app["dbname"]:
        raise SystemExit("OWNER_DATABASE_URL and DATABASE_URL point at different databases")
    db_name = str(owner["dbname"])

    with psycopg.connect(admin_url, autocommit=True) as conn:
        for name, password in ((OWNER_ROLE, owner["password"]), (APP_ROLE, app["password"])):
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone()
            verb = sql.SQL("ALTER" if exists else "CREATE")
            conn.execute(
                sql.SQL(
                    "{} ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD {}"
                ).format(verb, sql.Identifier(name), sql.Literal(password))
            )
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,)).fetchone():
            conn.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(db_name), sql.Identifier(OWNER_ROLE)
                )
            )

    with psycopg.connect(admin_url, dbname=db_name, autocommit=True) as conn:
        # Only a superuser may add `vector`; the migration role is not one.
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        conn.execute(sql.SQL("GRANT ALL ON SCHEMA public TO {}").format(sql.Identifier(OWNER_ROLE)))
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(APP_ROLE)))
