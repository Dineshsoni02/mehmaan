"""Start the API: `python -m app.server`. Address and port from API_HOST and API_PORT.

Uvicorn on its own believes X-Forwarded-For from this machine, and the Next.js server is
on this machine, so a visitor could choose their address. That is off here: `client_ip`
decides, and only for the proxies in TRUSTED_PROXIES.
"""

from __future__ import annotations

import os

import uvicorn

if __name__ == "__main__":
    reload = os.environ.get("RELOAD") == "1"
    uvicorn.run(
        "app.main:create_app",
        factory=True,
        host=os.environ.get("API_HOST", "127.0.0.1"),
        port=int(os.environ.get("API_PORT", "8010")),
        reload=reload,
        reload_dirs=["src"] if reload else None,
        proxy_headers=False,
        timeout_graceful_shutdown=2,
    )
