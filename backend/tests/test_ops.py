from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx

from app.config import Settings
from app.db import Database
from app.worker import beat
from conftest import alembic, drop, drop_and_create, serve
from tcp_proxy import TcpProxy


@asynccontextmanager
async def app_behind_proxy(settings: Settings) -> AsyncIterator[tuple[httpx.AsyncClient, TcpProxy]]:
    parts = urlsplit(settings.database_url.get_secret_value())
    assert parts.hostname
    assert parts.port
    proxy = TcpProxy(parts.hostname, parts.port)
    await proxy.start()
    url = parts._replace(netloc=parts.netloc.replace(f":{parts.port}", f":{proxy.port}")).geturl()
    changed = settings.model_copy(
        update={"database_url": type(settings.database_url)(url), "db_connect_timeout_s": 1}
    )
    try:
        async with serve(changed) as base, httpx.AsyncClient(base_url=base, timeout=15) as client:
            yield client, proxy
    finally:
        await proxy.cut()


async def test_X_OPS_01_health_and_readiness_with_database_up_then_down(
    settings: Settings,
) -> None:
    db = Database(settings)
    await beat(db)
    await db.close()
    async with app_behind_proxy(settings) as (client, proxy):
        assert (await client.get("/healthz")).status_code == 200
        ready = await client.get("/readyz")
        assert (ready.status_code, ready.json()["database"]) == (200, "up")

        await proxy.cut()
        assert (await client.get("/healthz")).status_code == 200
        down = await client.get("/readyz")
        assert (down.status_code, down.json()["database"]) == (503, "down")

        await proxy.start()
        assert (await client.get("/readyz")).status_code == 200


def test_X_OPS_02_migrations_up_down_one_step_and_up_again(db_env: dict[str, str]) -> None:
    name = "mehmaan_test_migrations"
    env = drop_and_create(name)
    for args in (("upgrade", "head"), ("downgrade", "-1"), ("upgrade", "head"), ("check",)):
        result = alembic(env, *args)
        # `check` fails if the models and the migrations have drifted apart.
        assert result.returncode == 0, f"alembic {args}: {result.stdout}{result.stderr}"
    drop(name)
