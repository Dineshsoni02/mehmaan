"""Errors the client is meant to handle. `code` is the contract; the web app turns it
into text in the reader's language."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, **detail: Any) -> None:
        super().__init__(code)
        self.status = status
        self.body: dict[str, Any] = {"code": code, "message": message, **detail}


def unauthorized(code: str = "sign_in_required", message: str = "Sign in first.") -> AppError:
    return AppError(401, code, message)


def not_found(what: str) -> AppError:
    return AppError(404, "not_found", f"{what} not found.")


class ReplayResponse(Exception):  # noqa: N818 - control flow, not an error
    """A repeated idempotency key: answer with the stored response."""

    def __init__(self, status: int, body: dict[str, Any] | None) -> None:
        super().__init__("replay")
        self.status = status
        self.body = body
