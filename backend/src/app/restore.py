"""What has to happen after a backup was restored. See docs/RUNBOOK.md."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterable

from cryptography.fernet import InvalidToken
from sqlalchemy import select

from app.config import get_settings
from app.db import Database
from app.erasure import Who, erase
from app.models import Booking, Customer, TenantDirectory
from app.private import Vault


async def erase_again(lines: Iterable[str]) -> int:
    """Each deletion is in the logs with the random IDs it covered. Doing one twice is
    harmless."""
    db, done = Database(get_settings()), 0
    try:
        for line in lines:
            # A container runtime may put a time or a name in front of our JSON.
            start = line.find("{")
            try:
                found = json.loads(line[start:]) if start >= 0 else None
            except ValueError:
                continue
            if not isinstance(found, dict) or not isinstance(found.get("erased"), dict):
                continue
            said = found["erased"]
            who = Who(
                **{
                    kind: [uuid.UUID(i) for i in said[kind]]
                    for kind in ("customers", "sessions", "bookings")
                }
            )
            tenant_id = uuid.UUID(said["tenant"])
            async with db.tenant_tx(tenant_id) as s:
                await erase(s, tenant_id, who)
            done += 1
    finally:
        await db.close()
    return done


async def check_key() -> tuple[int, int]:
    """How many names and numbers DATA_KEY can read, and how many it cannot."""
    settings = get_settings()
    vault, db = Vault(settings.data_key.get_secret_value()), Database(settings)
    good = bad = 0
    try:
        async with db.no_tenant_tx() as s:
            tenants = (await s.scalars(select(TenantDirectory.tenant_id))).all()
        for tenant_id in tenants:
            async with db.tenant_tx(tenant_id) as s:
                rows = [
                    *await s.execute(
                        select(Booking.name_sealed, Booking.phone_sealed).where(
                            Booking.tenant_id == tenant_id
                        )
                    ),
                    *await s.execute(
                        select(
                            Customer.name_sealed, Customer.phone_sealed, Customer.notes_sealed
                        ).where(Customer.tenant_id == tenant_id)
                    ),
                ]
            for sealed in (value for row in rows for value in row if value is not None):
                try:
                    vault.open(sealed)
                    good += 1
                except InvalidToken:
                    bad += 1
    finally:
        await db.close()
    return good, bad
