"""What LangGraph remembers between turns, in Postgres.

Each piece of work borrows one connection with the restaurant set on it, so row-level
security decides which threads it can see at all. The pool clears the setting when the
connection comes back.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings

TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")


async def _forget_tenant(conn: AsyncConnection[Any]) -> None:
    await conn.execute("RESET app.tenant_id")


class Memory:
    def __init__(self, settings: Settings) -> None:
        self._pool: AsyncConnectionPool[AsyncConnection[dict[str, Any]]] = AsyncConnectionPool(
            settings.database_url.get_secret_value(),
            min_size=0,
            max_size=settings.db_pool_size,
            open=False,
            timeout=5,
            reset=_forget_tenant,
            kwargs={
                "autocommit": True,
                "prepare_threshold": 0,
                "row_factory": dict_row,
                "connect_timeout": settings.db_connect_timeout_s,
                "options": "-c search_path=assistant_memory,public",
            },
        )

    async def open(self) -> None:
        await self._pool.open()

    async def close(self) -> None:
        await self._pool.close()

    @asynccontextmanager
    async def of(self, tenant_id: uuid.UUID) -> AsyncIterator[AsyncPostgresSaver]:
        async with self._pool.connection() as conn:
            await conn.execute("SELECT set_config('app.tenant_id', %s, false)", (str(tenant_id),))
            yield AsyncPostgresSaver(conn)


async def forget(db: AsyncSession, thread_ids: list[uuid.UUID]) -> None:
    """Delete threads inside a tenant's transaction, before the rows that own them."""
    for table in TABLES:
        await db.execute(
            text(f"DELETE FROM assistant_memory.{table} WHERE thread_id = ANY(:ids)"),  # noqa: S608
            {"ids": [str(i) for i in thread_ids]},
        )
