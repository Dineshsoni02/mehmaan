"""Operator commands: `python -m app.cli <command>`."""

from __future__ import annotations

import argparse
import os
import sys

from sqlalchemy import create_engine

from app.bootstrap import bootstrap
from app.config import MigrationSettings, sqlalchemy_url
from app.seed import create_tenant, find_tenant, seed_menu

DEMO_SLUG = "imli-lantern"


def _env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"{name} is not set. In development run `make setup` first.")
    return value


def cmd_bootstrap(_: argparse.Namespace) -> None:
    bootstrap(_env("ADMIN_DATABASE_URL"), _env("OWNER_DATABASE_URL"), _env("DATABASE_URL"))
    print("database roles and database ready")


def cmd_seed(args: argparse.Namespace) -> None:
    url = MigrationSettings().owner_database_url.get_secret_value()
    with create_engine(sqlalchemy_url(url)).begin() as conn:
        if find_tenant(conn, args.slug):
            print(f"{args.slug}: already there, nothing changed")
            return
        seed_menu(conn, create_tenant(conn, args.slug))
    print(f"{args.slug}: created")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("bootstrap", help="create roles and database").set_defaults(run=cmd_bootstrap)
    seed = sub.add_parser("seed", help="create the demo restaurant if it is missing")
    seed.add_argument("--slug", default=DEMO_SLUG)
    seed.set_defaults(run=cmd_seed)
    args = parser.parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    main(sys.argv[1:])
