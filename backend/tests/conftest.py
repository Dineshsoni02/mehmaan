"""Fixtures. Tests use their own database in the development Postgres container and
talk to a real server over real HTTP, so concurrency and streaming are real too."""

from __future__ import annotations

import asyncio
import base64
import os
import re
import socket
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
import uvicorn
from sqlalchemy import Engine, create_engine, event

from app.ai.model import Brain
from app.config import Settings, sqlalchemy_url
from app.main import create_app
from app.models import Base
from databases import TEST_DB, alembic, drop, drop_and_create
from fake_brain import ScriptedBrain
from restaurant import ORIGIN, Restaurant


@pytest.fixture(scope="session", autouse=True)
def every_statement_names_its_restaurant() -> Iterator[None]:
    """Row-level security is the second barrier, and it would hide a query that forgot the
    first. So every statement of the app is looked at, in every test. Allowed without the
    restaurant: one row by its primary key, which is how SQLAlchemy reads and saves a row it
    already has; that no such key comes from outside is what X-TEN-01 tests. A test that
    leaves the filter out on purpose says so in the statement."""
    tables = {t.name for t in Base.metadata.sorted_tables if "tenant_id" in t.c}
    names = "|".join(sorted(tables - {"tenant_directory"}))
    touches = re.compile(rf"\b(?:FROM|JOIN|UPDATE) (?:{names})\b")
    names_it = re.compile(r"\btenant_id = %\(")
    by_key = re.compile(r"WHERE (\w+)\.id = %\((?:pk_1|id|\1_id)\)s::UUID(?: FOR UPDATE)?$")
    bad: set[str] = set()

    def look(conn: Any, cursor: Any, statement: str, *_: Any) -> None:
        by_the_app = (conn.engine.url.username or "").endswith("_app")
        if (
            by_the_app
            and "on purpose" not in statement
            and touches.search(statement)
            and not names_it.search(statement)
            and not by_key.search(statement)
        ):
            bad.add(statement)  # also for work in the background, where nobody sees the error
            raise AssertionError(f"names no restaurant: {statement}")

    event.listen(Engine, "before_cursor_execute", look)
    yield
    event.remove(Engine, "before_cursor_execute", look)
    assert not bad, "\n\n".join(sorted(bad))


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
        data_key=base64.urlsafe_b64encode(b"test-only-key-not-for-real-use-x").decode(),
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
        rate_booking_ip_per_min=100_000,
        rate_booking_read_ip_per_min=100_000,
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
