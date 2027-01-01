"""Measure menu search: `make eval-search`. Needs no key. Uses its own database.

Prints the tables that are in docs/EVALS.md. `-v` also prints every miss.
"""

from __future__ import annotations

import asyncio
import os
import statistics
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

from pydantic import SecretStr
from sqlalchemy import create_engine, select
from tokenizers import Tokenizer

from app.ai import embed, search
from app.ai.tools import menu_for_prompt
from app.config import Settings, sqlalchemy_url
from app.db import Database
from app.menu import load_diner_menu
from app.models import MenuItem
from app.seed import create_tenant, seed_menu
from app.seed_data import Item
from databases import alembic, drop, drop_and_create
from evals.menus import grown
from evals.search_cases import CASES

NAME = "mehmaan_test_eval"
LIMIT = 8
MODES: tuple[search.Mode, ...] = ("words", "meaning", "both")


async def measure(
    db: Database, tenant: uuid.UUID, by_id: dict[uuid.UUID, Item], model: embed.LocalEmbedder
) -> None:
    print("| Cases, search | First is right | Right one in 8 | en | hi | hinglish | p50 | p95 |")
    print("|---|---|---|---|---|---|---|---|")
    for part in ("tune", "test"):
        cases = [c for c in CASES if c.part == part]
        for mode in MODES:
            first, top, times, misses = 0, [], [], []
            async with db.tenant_tx(tenant) as s:
                for case in cases:
                    for _ in range(3):
                        began = time.perf_counter()
                        ids = await search.find(s, model, tenant, case.text, limit=LIMIT, mode=mode)
                        times.append((time.perf_counter() - began) * 1000)
                    good = [case.want(by_id[i]) for i in ids]
                    first += bool(good) and good[0]
                    top.append(any(good))
                    if not good or not good[0]:
                        mark = "late" if any(good) else "MISS"
                        misses.append(f"{mark} {case.text!r}: {[by_id[i].en for i in ids[:3]]}")
            cells = [f"{first}/{len(cases)}", f"{sum(top)}/{len(cases)}"]
            for lang in ("en", "hi", "hinglish"):
                got = [hit for hit, c in zip(top, cases, strict=True) if c.lang == lang]
                cells.append(f"{sum(got)}/{len(got)}")
            times.sort()
            cells += [
                f"{statistics.median(times):.0f} ms",
                f"{times[len(times) * 95 // 100]:.0f} ms",
            ]
            print(f"| {part}, {mode} | " + " | ".join(cells) + " |")
            if "-v" in sys.argv:
                print(*misses, sep="\n")


async def main() -> None:
    folder = os.environ.get("SEARCH_MODEL_DIR", "")
    before = _memory()
    model = embed.load(folder)
    if model is None:
        raise SystemExit("Run `make search-model` first.")
    await model.query("warm up")
    print(f"Memory: {before} MB before loading the search model, {_memory()} MB after.\n")
    tokenizer = Tokenizer.from_file(str(Path(folder) / "tokenizer.json")).compile()
    env = drop_and_create(NAME)
    try:
        done = alembic(env, "upgrade", "head")
        if done.returncode:
            raise SystemExit(done.stderr)
        settings = Settings(
            database_url=SecretStr(env["DATABASE_URL"]),
            table_token_key=SecretStr("x" * 32),
            web_origin="http://x.test",
        )
        db = Database(settings)
        owner = create_engine(sqlalchemy_url(env["OWNER_DATABASE_URL"]))
        for size in (40, 400):
            menu = grown(size)
            with owner.begin() as conn:
                tenant = create_tenant(conn, f"eval-{size}")
                seed_menu(conn, tenant, menu)
            began = time.perf_counter()
            made = await search.refresh(db, model, tenant)
            took = time.perf_counter() - began
            by_name = {i.en: i for c in menu for i in c.items}
            async with db.tenant_tx(tenant) as s:
                rows = (await s.execute(select(MenuItem.id, MenuItem.name_en))).all()
                text = menu_for_prompt(await load_diner_menu(s, tenant))
            print(f"## {len(rows)} dishes ({made} vectors made in {took:.1f} s)\n")
            await measure(db, tenant, {i: by_name[n] for i, n in rows}, model)
            tokens = len(tokenizer.encode(text).ids)
            print(
                f"\nThe whole menu as prompt text: {len(text)} characters, {tokens} tokens by"
                " the search model's tokenizer (not Claude's).\n"
            )
        await db.close()
        owner.dispose()
    finally:
        drop(NAME)


def _memory() -> int:
    out = subprocess.run(  # noqa: S603
        ["/bin/ps", "-o", "rss=", "-p", str(os.getpid())],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(out.stdout) // 1024


if __name__ == "__main__":
    asyncio.run(main())
