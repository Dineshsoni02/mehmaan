"""The HTTP API. Run with `uvicorn app.main:create_app --factory`."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings, get_settings
from app.db import Database
from app.errors import AppError, ReplayResponse
from app.events import Hub
from app.limits import RateLimiter
from app.logs import configure_logging
from app.middleware import Edge, error_response
from app.routes import board, diner, staff
from app.worker import worker_alive

log = logging.getLogger("app")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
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
            try:
                yield
            finally:
                await hub.stop()
        finally:
            await db.close()

    app = FastAPI(title="mehmaan", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.state.limiter = RateLimiter()
    app.add_middleware(Edge, settings=settings, limiter=app.state.limiter)
    app.include_router(diner.router)
    app.include_router(staff.router)
    app.include_router(board.router)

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
        return JSONResponse(
            {
                "status": "ok" if working else "unavailable",
                "database": "up",
                "worker": "up" if working else "down",
            },
            status_code=200 if working else 503,
        )

    return app
