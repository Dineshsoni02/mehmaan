"""Fixtures. Tests use their own database in the development Postgres container and
talk to a real server over real HTTP, so concurrency and streaming are real too."""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx
import psycopg
import pytest
import uvicorn
from psycopg import sql
from sqlalchemy import Engine, create_engine

from app.ai.model import Brain
from app.bootstrap import bootstrap
from app.config import Settings, sqlalchemy_url
from app.main import create_app
from fake_brain import ScriptedBrain
from restaurant import ORIGIN, Restaurant

BACKEND = Path(__file__).resolve().parent.parent
TEST_DB = "mehmaan_test"


def with_db(url: str, name: str) -> str:
    return urlunsplit(urlsplit(url)._replace(path=f"/{name}"))


def drop(name: str) -> None:
    assert name.startswith(TEST_DB), "tests may only drop their own databases"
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


@pytest.fixture(scope="session")
def db_env() -> Iterator[dict[str, str]]:
    if "ADMIN_DATABASE_URL" not in os.environ:
        pytest.exit("Run the tests with `make test-api`, which loads .env", returncode=2)
    env = drop_and_create(TEST_DB)
    result = alembic(env, "upgrade", "head")
    assert result.returncode == 0, result.stderr
    yield env
    drop(TEST_DB)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


async def until_up(client: httpx.AsyncClient) -> None:
    for _ in range(300):
        try:
            if (await client.get("/healthz")).status_code == 200:
                return
        except httpx.TransportError:
            await asyncio.sleep(0.1)
    raise RuntimeError("the server did not start")


@asynccontextmanager
async def serve(settings: Settings, brain: Brain | None = None) -> AsyncIterator[str]:
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(settings, brain),
            host="127.0.0.1",
            port=0,
            log_config=None,
            lifespan="on",
            timeout_graceful_shutdown=1,
            proxy_headers=False,
        )
    )
    task = asyncio.create_task(server.serve())
    while not server.started:
        if task.done():
            task.result()
            raise RuntimeError("server stopped during startup")
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task


@pytest.fixture(scope="session")
def settings(db_env: dict[str, str]) -> Settings:
    return Settings(
        database_url=db_env["DATABASE_URL"],
        table_token_key="test-only-key-" + "x" * 32,
        web_origin=ORIGIN,
        cookie_secure=False,
        stream_beat_s=0.3,
        # Every test shares one address, so the shared server gets high limits.
        # The limits themselves are tested on their own server.
        rate_ip_per_min=1_000_000,
        rate_session_per_min=100_000,
        rate_login_ip_per_min=100_000,
        rate_login_user_per_min=100_000,
        rate_scan_ip_per_min=100_000,
        rate_chat_session_per_min=100_000,
        rate_chat_ip_per_min=100_000,
    )


@pytest.fixture(scope="session")
def model() -> ScriptedBrain:
    """The fake model behind the shared server. Tests that talk to it use `brain`."""
    return ScriptedBrain()


@pytest.fixture
def brain(model: ScriptedBrain) -> Iterator[ScriptedBrain]:
    model.reset()
    yield model
    model.reset()


@pytest.fixture(scope="session")
async def base_url(settings: Settings, model: ScriptedBrain) -> AsyncIterator[str]:
    async with serve(settings, model) as url:
        yield url


@pytest.fixture(scope="session")
def owner_engine(db_env: dict[str, str]) -> Iterator[Engine]:
    engine = create_engine(sqlalchemy_url(db_env["OWNER_DATABASE_URL"]))
    yield engine
    engine.dispose()


@pytest.fixture
async def make_restaurant(
    owner_engine: Engine, base_url: str, settings: Settings
) -> AsyncIterator[Callable[[], Awaitable[Restaurant]]]:
    """Each test gets its own restaurant, deleted afterwards."""
    made: list[Restaurant] = []

    async def make() -> Restaurant:
        restaurant = await asyncio.to_thread(Restaurant.create, owner_engine, base_url, settings)
        made.append(restaurant)
        return restaurant

    yield make
    for restaurant in made:
        await restaurant.close()


@pytest.fixture
async def rest(make_restaurant: Callable[[], Awaitable[Restaurant]]) -> Restaurant:
    return await make_restaurant()


@pytest.fixture
async def http(base_url: str) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(base_url=base_url) as client:
        yield client
