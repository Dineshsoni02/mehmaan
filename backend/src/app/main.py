"""The HTTP API. Run with `uvicorn app.main:create_app --factory`."""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from app.config import Settings, get_settings
from app.db import Database
from app.logs import configure_logging, request_id_var, tenant_id_var

log = logging.getLogger("app.http")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db = Database(settings)
        app.state.db = db
        try:
            await db.assert_safe_role()
            yield
        finally:
            await db.close()

    app = FastAPI(title="mehmaan", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = settings

    @app.middleware("http")
    async def access_log(request: Request, call_next: RequestResponseEndpoint) -> Response:
        supplied = request.headers.get("x-request-id", "")
        rid = supplied if _REQUEST_ID.match(supplied) else uuid.uuid4().hex
        request_id_var.set(rid)
        tenant_id_var.set(None)
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        route = request.scope.get("route")
        log.info(
            "request",
            extra={
                "method": request.method,
                # The route template, not the raw path: no IDs or tokens in logs.
                "route": getattr(route, "path", "unmatched"),
                "status": response.status_code,
                "ms": round((time.perf_counter() - started) * 1000, 1),
            },
        )
        return response

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz(request: Request) -> JSONResponse:
        db: Database = request.app.state.db
        try:
            await db.ping()
        except Exception as exc:
            log.warning("database not reachable", extra={"error": type(exc).__name__})
            return JSONResponse({"status": "unavailable", "database": "down"}, status_code=503)
        return JSONResponse({"status": "ok", "database": "up"})

    return app
