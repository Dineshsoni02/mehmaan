"""SQL used by migrations to protect tenant tables."""

from __future__ import annotations

APP_ROLE = "mehmaan_app"
CURRENT_TENANT = "nullif(current_setting('app.tenant_id', true), '')::uuid"


def protect(table: str, *, grants: str, tenant_column: str = "tenant_id") -> list[str]:
    """Policy, FORCE and the smallest grants the app role needs on one table."""
    check = f"{tenant_column} = {CURRENT_TENANT}"
    return [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY tenant_isolation ON {table} USING ({check}) WITH CHECK ({check})",
        f"GRANT {grants} ON {table} TO {APP_ROLE}",
    ]
