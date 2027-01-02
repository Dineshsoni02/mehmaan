"""Runs around every request. Plain ASGI instead of `@app.middleware`, because that
wrapper runs the route in another task, which hides context variables and gets in the
way of long event streams."""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Settings
from app.deps import SAFE_METHODS, client_ip
from app.errors import AppError
from app.limits import RateLimiter
from app.logs import request_id_var, tenant_id_var

log = logging.getLogger("app.http")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


def error_response(exc: AppError) -> JSONResponse:
    headers = {}
    if exc.status == 429:
        headers["Retry-After"] = str(exc.body.get("retry_after_s", 1))
    return JSONResponse(exc.body, status_code=exc.status, headers=headers)


class Edge:
    """Request ID, access log, cross-site request check, per-address limit."""

    def __init__(self, app: ASGIApp, *, settings: Settings, limiter: RateLimiter) -> None:
        self.app = app
        self.settings = settings
        self.limiter = limiter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        supplied = Headers(scope=scope).get("x-request-id", "")
        request_id = supplied if _REQUEST_ID.match(supplied) else uuid.uuid4().hex
        request_id_var.set(request_id)
        tenant_id_var.set(None)
        started = time.perf_counter()
        status = 500

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers.setdefault("Cache-Control", "no-store")
            await send(message)

        try:
            if refused := self._refuse(Request(scope)):
                await refused(scope, receive, send_with_headers)
            else:
                await self.app(scope, receive, send_with_headers)
        finally:
            log.info(
                "request",
                extra={
                    "method": scope["method"],
                    # The route template, not the raw path: no IDs or tokens in logs.
                    "route": getattr(scope.get("route"), "path", "unmatched"),
                    "status": status,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )

    def _refuse(self, request: Request) -> JSONResponse | None:
        if not request.url.path.startswith("/api/"):
            return None
        # Cookies are SameSite=Lax. On top of that, every changing request must carry our
        # own Origin and a header that a cross-site form cannot set.
        if request.method not in SAFE_METHODS and (
            request.headers.get("origin") not in self.settings.origins
            or request.headers.get("x-requested-with") != "mehmaan"
        ):
            return error_response(AppError(403, "cross_site", "Request refused."))
        try:
            self.limiter.check(f"ip:{client_ip(request)}", self.settings.rate_ip_per_min)
        except AppError as exc:
            return error_response(exc)
        return None
