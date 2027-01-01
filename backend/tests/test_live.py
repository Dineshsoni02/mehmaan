"""Live streams, the worker, and what happens when the database goes away."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx

from app.config import Settings
from app.db import Database
from app.worker import beat, run_once
from restaurant import Browser, Restaurant, fill, move, order, send
from test_ops import app_behind_proxy


class Stream:
    def __init__(self, response: httpx.Response) -> None:
        self._lines = response.aiter_lines()

    async def next(self, *, skip: tuple[str, ...] = ("beat",)) -> dict[str, Any]:
        event: dict[str, Any] = {}
        async with asyncio.timeout(5):
            async for line in self._lines:
                if line == "":
                    if event.get("event") and event["event"] not in skip:
                        return event
                    event = {}
                elif ": " in line:
                    name, value = line.split(": ", 1)
                    event[name] = json.loads(value) if name == "data" else value
        raise AssertionError("stream ended")


@asynccontextmanager
async def listen(client: Browser, path: str, **kwargs: Any) -> AsyncIterator[Stream]:
    async with client.stream("GET", path, **kwargs) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        yield Stream(response)


async def test_board_hears_about_a_new_order_at_once(rest: Restaurant) -> None:
    staff, diner = await rest.staff(), await rest.diner()
    cursor = (await staff.get("/api/staff/board")).json()["cursor"]
    async with listen(staff, f"/api/staff/stream?after={cursor}") as stream:
        await stream.next(skip=())  # the first beat: connected
        o = await order(diner, rest, {"Dal makhani": 1})
        event = await stream.next()
    assert event["data"] == {"kind": "order", "order_id": o["id"]}


async def test_M_RT_02_events_missed_while_away_arrive_once_and_in_order(rest: Restaurant) -> None:
    staff, diner = await rest.staff(), await rest.diner()
    first = await order(diner, rest, {"Dal makhani": 1})
    async with listen(staff, "/api/staff/stream?after=0") as stream:
        event = await stream.next()
        assert event["data"]["order_id"] == first["id"]
    away = [await order(diner, rest, {"Masala chai": 1}) for _ in range(2)]
    await move(staff, first["id"], "accepted")
    # Last-Event-ID wins over the older number in the address, as browsers send both.
    async with listen(
        staff, "/api/staff/stream?after=0", headers={"Last-Event-ID": event["id"]}
    ) as stream:
        got = [await stream.next() for _ in range(3)]
    assert [g["data"]["order_id"] for g in got] == [away[0]["id"], away[1]["id"], first["id"]]
    ids = [int(g["id"]) for g in got]
    assert ids == list(range(int(event["id"]) + 1, int(event["id"]) + 4))


async def test_concurrent_orders_never_leave_a_gap_in_the_stream(rest: Restaurant) -> None:
    """A reader that has seen number 7 must be able to trust that 6 will not turn up later."""
    staff = await rest.staff()
    diners = [await rest.diner(str(n)) for n in range(1, 13)]
    async with listen(staff, "/api/staff/stream?after=0") as stream:
        await stream.next(skip=())
        orders = await asyncio.gather(*(order(d, rest, {"Dal makhani": 1}) for d in diners))
        got = [await stream.next() for _ in orders]
    assert [int(g["id"]) for g in got] == list(range(1, 13))
    assert {g["data"]["order_id"] for g in got} == {o["id"] for o in orders}


async def test_M_TBL_02_a_diner_stream_carries_only_their_own_table(rest: Restaurant) -> None:
    staff, four, five = await rest.staff(), await rest.diner("4"), await rest.diner("5")
    async with listen(four, "/api/diner/stream?after=0") as stream:
        await stream.next(skip=())
        other = await order(five, rest, {"Dal makhani": 1})
        await staff.post("/api/staff/board/acknowledge", json={"order_ids": [other["id"]]})
        item = rest.items["Samosa (2 pieces)"]
        await staff.put(f"/api/staff/menu/items/{item}/stock", json={"in_stock": False})
        assert (await stream.next())["data"] == {"kind": "menu", "order_id": None}
        mine = await order(four, rest, {"Dal makhani": 1})
        assert (await stream.next())["data"]["order_id"] == mine["id"]


async def test_streams_end_when_the_session_does(rest: Restaurant) -> None:
    staff, diner = await rest.staff(), await rest.diner()
    async with listen(staff, "/api/staff/stream") as s, listen(diner, "/api/diner/stream") as d:
        await s.next(skip=())
        await d.next(skip=())
        await (await rest.staff("staff2")).post(f"/api/staff/tables/{rest.tables['4']}/clear")
        rest.sql("UPDATE staff_sessions SET revoked_at = now()")
        assert (await s.next(skip=("beat", "change", "reset")))["event"] == "ended"
        assert (await d.next(skip=("beat", "change", "reset")))["event"] == "ended"


async def test_too_old_a_position_starts_afresh(rest: Restaurant) -> None:
    staff, diner = await rest.staff(), await rest.diner()
    for _ in range(3):
        await order(diner, rest, {"Masala chai": 1})
    rest.sql("DELETE FROM stream_events WHERE seq < 3")
    async with listen(staff, "/api/staff/stream?after=0") as stream:
        event = await stream.next()
    assert (event["event"], event["id"]) == ("reset", "3")


async def test_open_streams_are_limited_per_session(rest: Restaurant) -> None:
    diner = await rest.diner()
    async with asyncio.TaskGroup() as group:
        ready = asyncio.Event()
        opened = 0

        async def hold() -> None:
            nonlocal opened
            async with listen(diner, "/api/diner/stream") as stream:
                await stream.next(skip=())
                opened += 1
                await ready.wait()

        tasks = [group.create_task(hold()) for _ in range(6)]
        while opened < 6:
            await asyncio.sleep(0.01)
        assert (await diner.get("/api/diner/stream")).status_code == 429
        ready.set()
        await asyncio.gather(*tasks)


async def test_database_down_gives_a_clear_error_and_loses_nothing(
    rest: Restaurant, settings: Settings
) -> None:
    async with app_behind_proxy(settings) as (client, proxy):
        rest.base_url = str(client.base_url)
        diner = await rest.diner()
        cart = await fill(diner, rest, {"Dal makhani": 1})
        await proxy.cut()
        down = await send(diner, cart)
        assert down.status_code == 503
        assert down.json()["code"] == "unavailable"
        assert (await client.get("/readyz")).status_code == 503
        assert rest.sql("SELECT count(*) FROM orders") == [(0,)]
        await proxy.start()
        sent = await send(diner, cart)
        assert sent.status_code == 201
        # "Sent" means stored: a server that dies right after the answer loses nothing.
        assert rest.sql("SELECT id::text FROM orders") == [(sent.json()["id"],)]


async def test_M_RT_02_stream_recovers_after_the_database_was_away(
    rest: Restaurant, settings: Settings
) -> None:
    async with app_behind_proxy(settings) as (client, proxy):
        direct = rest.base_url
        rest.base_url = str(client.base_url)
        staff = await rest.staff()
        await proxy.cut()
        rest.base_url = direct
        o = await order(await rest.diner(), rest, {"Dal makhani": 1})
        await proxy.start()
        async with listen(staff, "/api/staff/stream?after=0") as stream:
            assert (await stream.next())["data"]["order_id"] == o["id"]


async def test_X_OPS_01_a_dead_worker_has_its_own_signal(
    settings: Settings, http: httpx.AsyncClient, rest: Restaurant
) -> None:
    db = Database(settings)
    try:
        await beat(db)
        assert (await http.get("/readyz")).json() == {
            "status": "ok",
            "database": "up",
            "worker": "up",
        }
        rest.sql("UPDATE worker_heartbeats SET beat_at = now() - interval '1 minute'")
        stale = await http.get("/readyz")
        assert stale.status_code == 200, "ordering still works, so the API stays in service"
        assert stale.json() == {"status": "degraded", "database": "up", "worker": "down"}
        alarm = await http.get("/workerz")
        assert (alarm.status_code, alarm.json()) == (503, {"worker": "down"})
        await beat(db)
        assert (await http.get("/workerz")).status_code == 200
    finally:
        await db.close()


async def test_worker_process_times_out_orders_and_stops_cleanly(
    rest: Restaurant, db_env: dict[str, str], settings: Settings
) -> None:
    diner = await rest.diner()
    await order(diner, rest, {"Dal makhani": 1})
    await rest.change("UPDATE orders SET expires_at = now()")
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "app.worker",
        env={
            **os.environ,
            "DATABASE_URL": db_env["DATABASE_URL"],
            "TABLE_TOKEN_KEY": "k" * 32,
            "WEB_ORIGIN": settings.web_origin,
        },
        stdout=asyncio.subprocess.PIPE,
    )
    async with asyncio.timeout(15):
        while rest.sql("SELECT close_reason FROM orders") != [("timed_out",)]:
            await asyncio.sleep(0.1)
        process.send_signal(signal.SIGTERM)
        out, _ = await process.communicate()
    assert process.returncode == 0
    assert "worker stopped" in out.decode()


async def test_worker_tidies_up_only_what_is_finished(rest: Restaurant, settings: Settings) -> None:
    staff = await rest.staff()
    done, cooking = await rest.diner("1"), await rest.diner("2")
    o = await order(done, rest, {"Dal makhani": 1})
    for to in ("accepted", "preparing", "ready", "served"):
        await move(staff, o["id"], to)
    await order(cooking, rest, {"Dal makhani": 1})
    await rest.diner("3")
    rest.sql("UPDATE table_sessions SET opened_at = now() - interval '9 hours'")
    rest.sql(
        "UPDATE diner_sessions SET expires_at = now() WHERE table_session_id IN"
        " (SELECT id FROM table_sessions WHERE table_id IN (:one, :two))",
        one=rest.tables["1"],
        two=rest.tables["2"],
    )
    rest.sql("UPDATE stream_events SET at = now() - interval '2 days' WHERE seq = 1")
    rest.sql("UPDATE idempotency_keys SET created_at = now() - interval '3 days'")
    db = Database(settings)
    try:
        await run_once(db, settings, with_tidy=True)
    finally:
        await db.close()
    still_open = {
        t for (t,) in rest.sql("SELECT table_id FROM table_sessions WHERE closed_at IS NULL")
    }
    assert still_open == {rest.tables["2"], rest.tables["3"]}
    assert rest.sql("SELECT min(seq) FROM stream_events") == [(2,)]
    assert rest.sql("SELECT count(*) FROM idempotency_keys") == [(0,)]
