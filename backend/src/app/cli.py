"""Operator commands: `python -m app.cli <command>`."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, create_engine, select

from app.bootstrap import bootstrap
from app.config import MigrationSettings, sqlalchemy_url
from app.models import DiningTable
from app.security import TableToken
from app.seed import (
    create_staff,
    create_tenant,
    find_tenant,
    seed_menu,
    seed_offers,
    seed_policies,
    seed_tables,
    set_tenant,
)

DEMO_SLUG = "imli-lantern"


def _env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"{name} is not set. In development run `make setup` first.")
    return value


@contextmanager
def _owner_connection() -> Iterator[Connection]:
    url = MigrationSettings().owner_database_url.get_secret_value()
    engine = create_engine(sqlalchemy_url(url))
    try:
        with engine.begin() as conn:
            yield conn
    finally:
        engine.dispose()


def cmd_bootstrap(_: argparse.Namespace) -> None:
    bootstrap(_env("ADMIN_DATABASE_URL"), _env("OWNER_DATABASE_URL"), _env("DATABASE_URL"))
    print("database roles and database ready")


def cmd_seed(args: argparse.Namespace) -> None:
    with _owner_connection() as conn:
        if find_tenant(conn, args.slug):
            print(f"{args.slug}: already there, nothing changed")
            return
        tenant_id = create_tenant(conn, args.slug)
        seed_menu(conn, tenant_id)
        seed_tables(conn, tenant_id)
        seed_policies(conn, tenant_id)
        seed_offers(conn, tenant_id)
        for username, name, role, variable in (
            ("owner", "Asha", "owner", "SEED_OWNER_PASSWORD"),
            ("staff", "Ravi", "staff", "SEED_STAFF_PASSWORD"),
        ):
            create_staff(
                conn,
                tenant_id,
                username=username,
                display_name=name,
                role=role,
                password=_env(variable),
            )
    print(f"{args.slug}: created")


def cmd_create_staff(args: argparse.Namespace) -> None:
    password = getpass.getpass("Password (at least 10 characters): ")
    if len(password) < 10:
        raise SystemExit("Too short.")
    with _owner_connection() as conn:
        tenant_id = find_tenant(conn, args.slug)
        if tenant_id is None:
            raise SystemExit(f"No restaurant called {args.slug}")
        create_staff(
            conn,
            tenant_id,
            username=args.username,
            display_name=args.name,
            role=args.role,
            password=password,
        )
    print("created")


def cmd_links(args: argparse.Namespace) -> None:
    """Print table links, so the diner side can be opened without a phone camera."""
    with _owner_connection() as conn:
        tenant_id = find_tenant(conn, args.slug)
        if tenant_id is None:
            raise SystemExit(f"No restaurant called {args.slug}")
        set_tenant(conn, tenant_id)
        rows = conn.execute(
            select(DiningTable.id, DiningTable.label, DiningTable.code_version)
            .where(DiningTable.active)
            .order_by(DiningTable.label)
        ).all()
    for row in sorted(rows, key=lambda r: (len(r.label), r.label)):
        token = TableToken(tenant_id, row.id, row.code_version).sign(_env("TABLE_TOKEN_KEY"))
        print(f"Table {row.label:<4} {_env('WEB_ORIGIN')}/t/{token}")


def cmd_erase_again(args: argparse.Namespace) -> None:
    """After restoring a backup: delete again whoever was deleted since it was made."""
    from app.restore import erase_again

    done = asyncio.run(erase_again(args.log))
    print(f"repeated {done} deletions")


def cmd_check_key(_: argparse.Namespace) -> None:
    from app.restore import check_key

    good, bad = asyncio.run(check_key())
    print(f"names and numbers that DATA_KEY can read: {good}, cannot read: {bad}")
    if bad:
        raise SystemExit("This is not the key that the data was written with.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("bootstrap", help="create roles and database").set_defaults(run=cmd_bootstrap)
    seed = sub.add_parser("seed", help="create the demo restaurant if it is missing")
    seed.add_argument("--slug", default=DEMO_SLUG)
    seed.set_defaults(run=cmd_seed)
    links = sub.add_parser("links", help="print the table links of a restaurant")
    links.add_argument("--slug", default=DEMO_SLUG)
    links.set_defaults(run=cmd_links)
    staff = sub.add_parser("create-staff", help="add a staff account; asks for the password")
    staff.add_argument("--slug", default=DEMO_SLUG)
    staff.add_argument("--username", required=True)
    staff.add_argument("--name", required=True)
    staff.add_argument("--role", choices=("owner", "staff"), default="staff")
    staff.set_defaults(run=cmd_create_staff)
    again = sub.add_parser("erase-again", help="after a restore: repeat deletions from the logs")
    again.add_argument("log", type=argparse.FileType("r"), help="API and worker logs, or -")
    again.set_defaults(run=cmd_erase_again)
    sub.add_parser("check-key", help="can DATA_KEY read what is stored?").set_defaults(
        run=cmd_check_key
    )
    args = parser.parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    main(sys.argv[1:])
