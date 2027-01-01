"""Names and phone numbers are stored encrypted, so a copy of the database does not show them."""

from __future__ import annotations

import hashlib
import hmac

from cryptography.fernet import Fernet, MultiFernet


class Vault:
    """`keys`: one or more, comma separated. The first encrypts; all of them can decrypt, so
    a key can be replaced without losing anything."""

    def __init__(self, keys: str) -> None:
        parts = [k.strip() for k in keys.split(",") if k.strip()]
        self._fernet = MultiFernet([Fernet(k) for k in parts])
        # From the last key, which is the oldest: fingerprints must not change with a new one.
        self._mac_key = hashlib.sha256(b"fingerprint" + parts[-1].encode()).digest()

    def seal(self, text: str) -> bytes:
        return self._fernet.encrypt(text.encode())

    def open(self, sealed: bytes) -> str:
        return self._fernet.decrypt(sealed).decode()

    def fingerprint(self, *parts: str) -> bytes:
        """Equal for equal input, and useless without the key."""
        return hmac.new(self._mac_key, "\x00".join(parts).encode(), hashlib.sha256).digest()


def mask(phone: str) -> str:
    return f"•••• {phone[-4:]}"
