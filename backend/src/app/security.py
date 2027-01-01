"""Passwords, session cookies and the signed tokens inside table QR codes."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import secrets
import struct
import time
import uuid
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_hasher = PasswordHasher()
# Checked when the user does not exist, so both cases take about the same time.
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


async def verify_password(password_hash: str | None, password: str) -> bool:
    def check() -> bool:
        try:
            _hasher.verify(password_hash or _DUMMY_HASH, password)
        except (VerifyMismatchError, InvalidHashError):
            return False
        return password_hash is not None

    return await asyncio.to_thread(check)


@dataclass(frozen=True)
class CookieToken:
    """`<tenant id>.<random secret>`.

    The tenant ID only says where to look. Changing it finds nothing, because the
    secret's hash exists in one tenant only.
    """

    tenant_id: uuid.UUID
    secret: str

    @classmethod
    def new(cls, tenant_id: uuid.UUID) -> CookieToken:
        return cls(tenant_id, secrets.token_urlsafe(32))

    @classmethod
    def parse(cls, value: str | None) -> CookieToken | None:
        if not value or len(value) > 200 or "." not in value:
            return None
        tenant, secret = value.split(".", 1)
        try:
            return cls(uuid.UUID(tenant), secret)
        except ValueError:
            return None

    @property
    def value(self) -> str:
        return f"{self.tenant_id.hex}.{self.secret}"

    @property
    def hash(self) -> bytes:
        return hashlib.sha256(self.secret.encode()).digest()


_TOKEN = struct.Struct(">B16s16sII")  # format, tenant, table, code version, expiry (0 = none)
_MAC_BYTES = 16


@dataclass(frozen=True)
class TableToken:
    """What a table's QR code holds: which table, which code version. No personal data."""

    tenant_id: uuid.UUID
    table_id: uuid.UUID
    code_version: int
    expires_at: int = 0

    def sign(self, key: str) -> str:
        body = _TOKEN.pack(
            1, self.tenant_id.bytes, self.table_id.bytes, self.code_version, self.expires_at
        )
        return base64.urlsafe_b64encode(body + _mac(key, body)).rstrip(b"=").decode()

    @classmethod
    def verify(cls, token: str, key: str, *, now: float | None = None) -> TableToken | None:
        """None for anything malformed, tampered with or expired.

        Rotation is checked by the caller, which knows the table's current version.
        """
        if len(token) > 120:
            return None
        try:
            raw = base64.b64decode(
                token.encode("ascii") + b"=" * (-len(token) % 4), altchars=b"-_", validate=True
            )
        except (UnicodeEncodeError, binascii.Error):
            return None
        if len(raw) != _TOKEN.size + _MAC_BYTES:
            return None
        body, mac = raw[: _TOKEN.size], raw[_TOKEN.size :]
        if not hmac.compare_digest(mac, _mac(key, body)):
            return None
        fmt, tenant, table, version, expires_at = _TOKEN.unpack(body)
        if fmt != 1 or (expires_at and expires_at <= (now or time.time())):
            return None
        return cls(uuid.UUID(bytes=tenant), uuid.UUID(bytes=table), version, expires_at)


def _mac(key: str, body: bytes) -> bytes:
    return hmac.new(key.encode(), b"table-token" + body, hashlib.sha256).digest()[:_MAC_BYTES]
