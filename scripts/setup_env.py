"""Create the git-ignored .env for local development.

Random passwords are generated here, so none is ever typed, printed or committed.
An existing .env is never overwritten: only missing names are added.
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
from pathlib import Path

ENV = Path(__file__).resolve().parent.parent / ".env"


def main() -> None:
    current: dict[str, str] = {}
    if ENV.exists():
        for line in ENV.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                name, value = line.split("=", 1)
                current[name.strip()] = value.strip()

    def pick(name: str, default: str) -> str:
        return current.get(name) or os.environ.get(name) or default

    db_port, api_port, web_port = (
        pick("DB_PORT", "5441"),
        pick("API_PORT", "8010"),
        pick("WEB_PORT", "3010"),
    )
    admin = pick("DB_ADMIN_PASSWORD", secrets.token_hex(24))
    owner = pick("DB_OWNER_PASSWORD", secrets.token_hex(24))
    app = pick("DB_APP_PASSWORD", secrets.token_hex(24))
    db_name = pick("DB_NAME", "mehmaan")
    host = f"127.0.0.1:{db_port}"
    # Two copies of this folder must not share containers. A copy set up before this line
    # existed keeps its old name, and with it its data.
    here = hashlib.sha256(str(ENV.parent).encode()).hexdigest()[:8]
    wanted = {
        "COMPOSE_PROJECT_NAME": "mehmaan" if current else f"mehmaan-{here}",
        "DB_PORT": db_port,
        "API_PORT": api_port,
        "WEB_PORT": web_port,
        "DB_NAME": db_name,
        "DB_ADMIN_PASSWORD": admin,
        "DB_OWNER_PASSWORD": owner,
        "DB_APP_PASSWORD": app,
        # Superuser: only for creating roles and databases.
        "ADMIN_DATABASE_URL": f"postgresql://postgres:{admin}@{host}/postgres",
        # Owns the tables: only for migrations and seeding.
        "OWNER_DATABASE_URL": f"postgresql://mehmaan_owner:{owner}@{host}/{db_name}",
        # What the API and worker use. Row-level security applies to it.
        "DATABASE_URL": f"postgresql://mehmaan_app:{app}@{host}/{db_name}",
        "TABLE_TOKEN_KEY": secrets.token_hex(32),
        # Encrypts names and phone numbers of bookings.
        "DATA_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        "WEB_ORIGIN": f"http://localhost:{web_port}",
        "API_INTERNAL_URL": f"http://127.0.0.1:{api_port}",
        "COOKIE_SECURE": "false",
        # Nothing sits in front of Next.js here, so X-Forwarded-For could be made up.
        # In production: the addresses of your proxies and of the Next.js server.
        "TRUSTED_PROXIES": "",
        "SEED_OWNER_PASSWORD": secrets.token_urlsafe(12),
        "SEED_STAFF_PASSWORD": secrets.token_urlsafe(12),
    }
    missing = {k: v for k, v in wanted.items() if k not in current}
    if missing:
        fd = os.open(ENV, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "a") as fh:
            fh.writelines(f"{k}={v}\n" for k, v in missing.items())
    print(f".env ready ({len(missing)} values added, {len(current)} kept)")


if __name__ == "__main__":
    main()
