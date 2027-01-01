"""M-LOAD-01: a short burst, like a full evening in a few restaurants: `make load`.

Starts its own API, worker and web server on a database of its own, and plays guests and
tablets against them over HTTP. Nothing is mocked; the assistant is off. Prints a table for
docs/LOAD.md. The player shares the machine with what it measures, so its own processor
time is printed too: near 100 % means that the player was the limit, not the app.
"""

from __future__ import annotations

import asyncio
import json
import os
import platform
import re
import signal
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable, Sequence
from functools import partial
from typing import Any

import httpx
from sqlalchemy import create_engine

from app.config import Settings, sqlalchemy_url
from databases import BACKEND, alembic, drop, drop_and_create
from restaurant import ORIGIN, Browser, Restaurant, fill, send

DB = "mehmaan_test_load"
API, WEB = "http://127.0.0.1:8210", "http://127.0.0.1:3210"
WEB_DIR = BACKEND.parent / "web"
RESTAURANTS, TABLES, ROUNDS = 5, 12, 3  # three unanswered orders is the limit per table


def percentile(values: list[float], p: int) -> float:
    return sorted(values)[min(len(values) - 1, len(values) * p // 100)]


def cpu_seconds(groups: dict[str, int]) -> dict[str, float]:
    """Processor time so far of each process group, and of the database container."""
    used = dict.fromkeys(groups, 0.0)
    out = subprocess.run(
        ["ps", "-A", "-o", "pgid=,time="], capture_output=True, text=True, check=True
    ).stdout
    for line in out.splitlines():
        group, clock = line.split()
        for name, wanted in groups.items():
            if int(group) == wanted:
                parts = [float(x) for x in re.split("[:-]", clock)]
                used[name] += sum(x * 60**i for i, x in enumerate(reversed(parts)))
    stat = subprocess.run(
        ["docker", "compose", "exec", "-T", "db", "cat", "/sys/fs/cgroup/cpu.stat"],
        cwd=BACKEND.parent,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    used["postgres"] = int(stat.split()[1]) / 1e6
    used["player"] = time.process_time()
    return used


class Burst:
    def __init__(self, groups: dict[str, int]) -> None:
        self.groups = groups
        self.errors: list[str] = []

    async def run(
        self, what: str, at_once: int, jobs: Sequence[Callable[[], Awaitable[httpx.Response]]]
    ) -> None:
        times: list[float] = []
        gate = asyncio.Semaphore(at_once)

        async def one(job: Callable[[], Awaitable[httpx.Response]]) -> None:
            async with gate:
                began = time.perf_counter()
                try:
                    response = await job()
                except httpx.HTTPError as e:
                    self.errors.append(f"{what}: {type(e).__name__}")
                    return
                times.append((time.perf_counter() - began) * 1000)
                if response.status_code >= 400:
                    self.errors.append(f"{what}: {response.status_code} {response.text[:100]}")

        before, began = cpu_seconds(self.groups), time.perf_counter()
        await asyncio.gather(*(one(job) for job in jobs))
        took = time.perf_counter() - began
        after = cpu_seconds(self.groups)
        busy = ", ".join(f"{k} {100 * (after[k] - before[k]) / took:.0f}" for k in after)
        p50, p95, p99 = (percentile(times, p) for p in (50, 95, 99))
        print(
            f"| {what} | {at_once} | {len(jobs)} | {len(jobs) / took:.0f} "
            f"| {p50:.0f} | {p95:.0f} | {p99:.0f} | {busy} |",
            flush=True,
        )


async def board(staff: Browser, seen: dict[str, float], ready: asyncio.Event) -> None:
    """One tablet's stream. Notes when it hears of each order."""
    async with staff.stream("GET", "/api/staff/stream?after=0", timeout=60) as response:
        assert response.status_code == 200, response.status_code
        kind = ""
        async for line in response.aiter_lines():
            ready.set()
            if line.startswith("event: "):
                kind = line.removeprefix("event: ")
            elif line.startswith("data: ") and kind == "change":
                order_id = json.loads(line.removeprefix("data: ")).get("order_id")
                if order_id:
                    seen.setdefault(order_id, time.perf_counter())


async def play(base: str, where: str, rests: list[Restaurant], burst: Burst) -> None:
    for r in rests:
        r.base_url = base
    guests = [(r, await r.diner(label)) for r in rests for label in list(r.tables)[:TABLES]]
    for at_once in (10, 50, 100):
        jobs = [partial(g.get, "/api/diner/menu") for _, g in guests] * 10
        await burst.run(f"{where}: menu", at_once, jobs)
    if base == WEB:
        for at_once in (10, 50):
            jobs = [partial(g.get, "/menu") for _, g in guests] * 3
            await burst.run(f"{where}: first page", at_once, jobs)

    tablets: list[tuple[dict[str, float], asyncio.Task[None]]] = []
    for r in rests:
        for name in ("owner", "staff", "staff2"):
            staff = await r.staff(name)
            for _ in range(2):
                seen: dict[str, float] = {}
                ready = asyncio.Event()
                task = asyncio.create_task(board(staff, seen, ready))
                tablets.append((seen, task))
                await asyncio.wait_for(ready.wait(), 20)
    done: dict[str, float] = {}

    async def submit(guest: Browser, cart: dict[str, Any]) -> httpx.Response:
        response = await send(guest, cart)
        if response.status_code == 201:
            done[response.json()["id"]] = time.perf_counter()
        return response

    for _ in range(ROUNDS):
        carts = [(g, await fill(g, r, {"Dal makhani": 1, "Masala chai": 2})) for r, g in guests]
        jobs = [partial(submit, g, c) for g, c in carts]
        await burst.run(f"{where}: submit, {len(tablets)} boards open", len(jobs), jobs)
    await asyncio.sleep(3)
    late: list[float] = []
    lost = 0
    for order_id, at in done.items():
        heard = [seen[order_id] for seen, _ in tablets if order_id in seen]
        lost += 6 - len(heard)
        late += [max(0.0, t - at) * 1000 for t in heard]
    print(
        f"| {where}: order to board, after the guest's answer | | {len(late)} | "
        f"| {percentile(late, 50):.0f} | {percentile(late, 95):.0f} | {percentile(late, 99):.0f} "
        f"| {lost} not heard |"
    )
    burst.errors += [f"{where}: a board missed an order"] * lost
    for _, task in tablets:
        task.cancel()
    await asyncio.gather(*(t for _, t in tablets), return_exceptions=True)
    for r in rests:
        while r.clients:
            await r.clients.pop().aclose()
        r.sql("DELETE FROM orders")


async def up(url: str) -> None:
    async with asyncio.timeout(60), httpx.AsyncClient() as client:
        while True:
            try:
                if (await client.get(url)).status_code < 500:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.2)


def start(env: dict[str, str]) -> dict[str, subprocess.Popen[bytes]]:
    """Each in a process group of its own, so that it can be measured and stopped as one."""
    next_js = ["node", "node_modules/next/dist/bin/next", "start", "--hostname", "127.0.0.1"]
    commands = {
        "API": [sys.executable, "-m", "app.server"],
        "worker": [sys.executable, "-m", "app.worker"],
        "web": [*next_js, "--port", WEB.rsplit(":", 1)[1]],
    }
    return {
        name: subprocess.Popen(
            command,
            cwd=WEB_DIR if name == "web" else BACKEND,
            env=env,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
        )
        for name, command in commands.items()
    }


async def main() -> int:
    if not (WEB_DIR / ".next-e2e" / "BUILD_ID").exists():
        raise SystemExit("Build the web app first: `make load` does.")
    env = {**os.environ, **drop_and_create(DB)}
    migrated = alembic(env, "upgrade", "head")
    assert migrated.returncode == 0, migrated.stderr
    env |= {
        "API_PORT": API.rsplit(":", 1)[1],
        "WEB_ORIGIN": ORIGIN,
        "API_INTERNAL_URL": API,
        "NEXT_DIST_DIR": ".next-e2e",
        "ANTHROPIC_API_KEY": "",
        "SEARCH_MODEL_DIR": "",
        # One machine plays everybody. The limits per session stay as they are.
        "RATE_IP_PER_MIN": "1000000",
        "RATE_LOGIN_IP_PER_MIN": "1000",
        "RATE_SCAN_IP_PER_MIN": "10000",
    }
    started = start(env)
    settings = Settings(_env_file=None)
    engine = create_engine(sqlalchemy_url(env["OWNER_DATABASE_URL"]))
    burst = Burst({name: p.pid for name, p in started.items()})
    try:
        await up(f"{API}/readyz")
        await up(f"{WEB}/staff/login")
        rests = [Restaurant.create(engine, API, settings) for _ in range(RESTAURANTS)]
        print(
            f"{platform.platform()}, {os.cpu_count()} cores,"
            f" load average before: {os.getloadavg()[0]:.1f}"
        )
        print("| What | At once | Requests | Per second | p50 ms | p95 | p99 | CPU, % of a core |")
        print("|---|---|---|---|---|---|---|---|")
        await play(API, "API", rests, burst)
        await play(WEB, "Web", rests, burst)
        print(f"load average after: {os.getloadavg()[0]:.1f}")
        print(f"errors: {len(burst.errors)}", *sorted(set(burst.errors))[:10], sep="\n")
    finally:
        for p in started.values():
            os.killpg(p.pid, signal.SIGTERM)
        for p in started.values():
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
        engine.dispose()
        drop(DB)
    return 1 if burst.errors else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
