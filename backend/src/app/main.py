"""The HTTP API. Run with `python -m app.server`."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.ai import embed
from app.ai.guard import Guard
from app.ai.memory import Memory
from app.ai.model import Brain, connect
from app.ai.runner import Runner
from app.config import Settings, get_settings
from app.db import Database
from app.errors import AppError, ReplayResponse
from app.events import Hub
from app.limits import RateLimiter
from app.logs import configure_logging
from app.middleware import Edge, error_response
from app.private import Vault
from app.routes import (
    board,
    bookings,
    chat,
    customers,
    demo,
    diner,
    guest,
    offers,
    reports,
    requests,
    staff,
)
from app.worker import worker_alive

log = logging.getLogger("app")


def create_app(settings: Settings | None = None, brain: Brain | None = None) -> FastAPI:
    """`brain` is for tests. Without it the real one is used if there is a key, or none."""
    settings = settings or get_settings()
    brain = brain or connect(demo.saved_key(settings) or settings)
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = Database(settings)
        app.state.db = db
        try:
            await db.assert_safe_role()
            hub = Hub(db)
            app.state.hub = hub
            hub.start()
            memory = Memory(settings)
            await memory.open()
            guard = Guard(brain, db, settings)
            app.state.guard = guard
            # Only the assistant searches by meaning, so without it the model is not loaded.
            embedder = (
                embed.load(settings.search_model_dir)
                if guard.configured or settings.demo_mode  # there a key can still come
                else None
            )
            runner = Runner(db, memory, guard, embedder, settings)
            app.state.runner = runner
            runner.start()
            log.info(
                "started",
                extra={"assistant": guard.configured, "search_by_meaning": embedder is not None},
            )
            try:
                yield
            finally:
                await runner.stop()
                await memory.close()
                await hub.stop()
        finally:
            await db.close()

    app = FastAPI(title="mehmaan", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.state.vault = Vault(settings.data_key.get_secret_value())
    app.state.limiter = RateLimiter()
    app.add_middleware(Edge, settings=settings, limiter=app.state.limiter)
    app.include_router(diner.router)
    app.include_router(chat.router)
    app.include_router(offers.router)
    app.include_router(requests.router)
    app.include_router(staff.router)
    app.include_router(board.router)
    app.include_router(bookings.router)
    app.include_router(guest.router)
    app.include_router(customers.router)
    app.include_router(reports.router)
    if settings.demo_mode:  # otherwise these addresses do not exist
        app.include_router(demo.router)

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError) -> JSONResponse:
        return error_response(exc)

    @app.exception_handler(ReplayResponse)
    async def replay(_: Request, exc: ReplayResponse) -> JSONResponse:
        return JSONResponse(exc.body, status_code=exc.status, headers={"Idempotent-Replay": "true"})

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Field names and reasons only. The input itself is not echoed back.
        fields = [{"loc": e["loc"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse(
            {"code": "invalid", "message": "Some fields are not valid.", "fields": fields},
            status_code=422,
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_error(_: Request, exc: SQLAlchemyError) -> JSONResponse:
        # Every change is one transaction, so it is saved whole or not at all. If the
        # connection dies during the commit we cannot know which; a retry with the same
        # idempotency key is safe either way.
        log.error("database error", extra={"error": type(exc).__name__}, exc_info=exc)
        return JSONResponse(
            {"code": "unavailable", "message": "Could not confirm that. Please try again."},
            status_code=503,
            headers={"Retry-After": "2"},
        )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz(request: Request) -> JSONResponse:
        db: Database = request.app.state.db
        try:
            working = await worker_alive(db)
        except Exception as exc:
            log.warning("database not reachable", extra={"error": type(exc).__name__})
            return JSONResponse({"status": "unavailable", "database": "down"}, status_code=503)
        # Only the database decides. Without the worker diners can still order and staff can
        # still answer, so taking the API out of service would make a small fault a big one.
        return JSONResponse(
            {
                "status": "ok" if working else "degraded",
                "database": "up",
                "worker": "up" if working else "down",
            }
        )

    @app.get("/workerz")
    async def workerz(request: Request) -> JSONResponse:
        """The worker's own alarm: point a second monitor here."""
        try:
            working = await worker_alive(request.app.state.db)
        except Exception:
            return JSONResponse({"worker": "unknown"}, status_code=503)
        return JSONResponse(
            {"worker": "up" if working else "down"}, status_code=200 if working else 503
        )

    return app
