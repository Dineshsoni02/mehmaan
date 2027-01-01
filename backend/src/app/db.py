"""Database access.

The one rule: tenant data is only touched inside `tenant_tx`. It sets the tenant
for that transaction (the same as SET LOCAL), so a pooled connection cannot carry
it to the next request. Without it, row-level security returns no rows.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings, sqlalchemy_url


class UnsafeDatabaseRoleError(RuntimeError):
    """The app's database role could bypass row-level security."""


class Database:
    def __init__(self, settings: Settings) -> None:
        self.url = settings.database_url.get_secret_value()
        self.connect_timeout = settings.db_connect_timeout_s
        self.engine: AsyncEngine = create_async_engine(
            sqlalchemy_url(self.url),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_pre_ping=True,
            pool_timeout=5,
            hide_parameters=True,  # values must not reach the logs inside an error message
            connect_args={"connect_timeout": settings.db_connect_timeout_s},
        )
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def tenant_tx(self, tenant_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
        async with self._sessions() as session, session.begin():
            await session.execute(
                text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)}
            )
            yield session

    @asynccontextmanager
    async def no_tenant_tx(self) -> AsyncIterator[AsyncSession]:
        """For tables without tenant data: the directory and the worker heartbeat."""
        async with self._sessions() as session, session.begin():
            yield session

    async def ping(self) -> None:
        async with self.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    async def assert_safe_role(self) -> None:
        """Refuse to run as a role that row-level security does not bind.

        Postgres skips the policies for superusers, BYPASSRLS roles and (unless
        forced) table owners, silently. So check at startup instead of trusting
        the configuration.
        """
        async with self.engine.connect() as conn:
            role = (
                await conn.execute(
                    text(
                        "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles"
                        " WHERE rolname = current_user"
                    )
                )
            ).one()
            owned = (
                await conn.execute(
                    text(
                        "SELECT count(*) FROM pg_class c JOIN pg_namespace n"
                        " ON n.oid = c.relnamespace WHERE n.nspname = 'public'"
                        " AND c.relkind IN ('r','p')"
                        " AND pg_has_role(current_user, c.relowner, 'MEMBER')"
                    )
                )
            ).scalar_one()
            unprotected = (
                (
                    await conn.execute(
                        text(
                            "SELECT c.relname FROM pg_class c"
                            " JOIN pg_namespace n ON n.oid = c.relnamespace"
                            " WHERE n.nspname = 'public' AND c.relkind IN ('r','p')"
                            " AND (c.relname = 'tenants' OR EXISTS ("
                            "   SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.oid"
                            "   AND a.attname = 'tenant_id' AND NOT a.attisdropped))"
                            " AND c.relname <> 'tenant_directory'"
                            " AND NOT (c.relrowsecurity AND c.relforcerowsecurity)"
                        )
                    )
                )
                .scalars()
                .all()
            )
        problems = []
        if role.rolsuper:
            problems.append("it is a superuser")
        if role.rolbypassrls:
            problems.append("it has BYPASSRLS")
        if owned:
            problems.append(f"it owns {owned} tables, directly or through a role")
        if unprotected:
            problems.append(f"row-level security is not forced on {sorted(unprotected)}")
        if problems:
            raise UnsafeDatabaseRoleError(
                f"Refusing to start: database role {role.rolname!r} is unsafe: "
                + "; ".join(problems)
            )

    async def close(self) -> None:
        await self.engine.dispose()
