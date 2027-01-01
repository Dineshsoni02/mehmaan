"""X-OPS-03, with the same scripts that the runbook names."""

from __future__ import annotations

import io
import logging
import os
import stat
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest

from app import restore
from app.config import Settings
from app.logs import JsonFormatter
from chatting import say
from conftest import serve
from databases import BACKEND, TEST_DB, drop, with_db
from fake_brain import ScriptedBrain, route
from restaurant import PASSWORD, Browser, Restaurant, move, order
from test_bookings import book, local
from test_customers import ME, NUMBERS, say_yes

SCRIPTS = BACKEND.parent / "scripts"


def everything(name: str) -> dict[str, tuple[int, str]]:
    """Every row of every table, as the superuser sees it: how many, and a checksum."""
    with psycopg.connect(with_db(os.environ["ADMIN_DATABASE_URL"], name)) as conn:
        tables = conn.execute(
            "SELECT format('%I.%I', schemaname, tablename) FROM pg_tables"
            " WHERE schemaname IN ('public', 'assistant_memory')"
        ).fetchall()
        found = {}
        for (table,) in tables:
            row = conn.execute(
                "SELECT count(*), md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), ''))"
                f" FROM {table} t"
            ).fetchone()
            assert row
            found[table] = (row[0], row[1])
        return found


def run(script: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SCRIPTS / script), *args],
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=False,
    )


async def test_X_OPS_03_a_backup_is_restored_into_a_fresh_database(
    rest: Restaurant,
    brain: ScriptedBrain,
    settings: Settings,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rest.sql("UPDATE tenants SET bookings_enabled = true")
    leaves, stays, staff = await rest.diner("1"), await rest.diner("2"), await rest.staff()
    await say_yes(leaves, name="Leaves", messages=True, phone=NUMBERS[0])
    await say_yes(stays, name="Stays", messages=True, phone=NUMBERS[1])
    brain.will(route("menu"), "We have paneer.")
    await say(leaves, "Hello")
    await move(staff, (await order(leaves, rest, {"Kulfi": 2}))["id"], "accepted")
    assert (await book(rest, local(2, 20), phone=NUMBERS[0])).status_code == 201

    folder = tmp_path / "backups"
    folder.mkdir()
    old = folder / f"{TEST_DB}-20200101T000000Z.dump"
    old.touch()
    past = (datetime.now(UTC) - timedelta(days=30)).timestamp()
    os.utime(old, (past, past))
    before = everything(TEST_DB)
    made = run("backup.sh", TEST_DB, BACKUP_DIR=str(folder))
    assert made.returncode == 0, made.stderr
    assert everything(TEST_DB) == before, "nothing else ran meanwhile"
    [file] = folder.iterdir()  # the old one is gone, and no half-written one is left
    assert made.stdout.strip() == str(file)
    assert stat.S_IMODE(file.stat().st_mode) == 0o600

    # One guest is deleted after the backup was made.
    caplog.set_level(logging.INFO)
    caplog.clear()
    assert (await leaves.delete(ME)).status_code == 200
    logs = "\n".join(JsonFormatter().format(r) for r in caplog.records)

    name = f"{TEST_DB}_restored"
    drop(name)
    try:
        refused = run("restore.sh", str(file), TEST_DB)
        assert refused.returncode == 1, "an existing database is never touched"
        assert "exists" in refused.stderr
        key = settings.data_key.get_secret_value()
        done = run("restore.sh", str(file), name, DATA_KEY=key)
        assert done.returncode == 0, done.stderr
        assert "cannot read: 0" in done.stdout
        assert everything(name) == before

        url = type(settings.database_url)(with_db(os.environ["DATABASE_URL"], name))
        restored = settings.model_copy(update={"database_url": url})
        monkeypatch.setattr(restore, "get_settings", lambda: restored)
        assert await restore.erase_again(io.StringIO(logs)) == 1

        # The app works on it, with the same accounts, and sees only what it may.
        with psycopg.connect(url.get_secret_value()) as conn:
            assert conn.execute("SELECT count(*) FROM customers").fetchone() == (0,), "RLS is on"
        async with serve(restored) as base, Browser(base_url=base, timeout=20) as owner:
            login = {"restaurant": rest.slug, "username": "owner", "password": PASSWORD}
            assert (await owner.post("/api/staff/login", json=login)).status_code == 200
            guests = (await owner.get("/api/staff/customers")).json()["customers"]
            assert [g["name"] for g in guests] == ["Stays"]
            [back] = (await owner.get("/api/staff/board")).json()["orders"]
            assert (back["state"], back["item_count"]) == ("accepted", 2)
    finally:
        drop(name)


def test_X_OPS_03_a_broken_backup_is_noticed(tmp_path: Path) -> None:
    missing = run("backup.sh", f"{TEST_DB}_nowhere", BACKUP_DIR=str(tmp_path))
    assert missing.returncode != 0
    assert list(tmp_path.iterdir()) == []
