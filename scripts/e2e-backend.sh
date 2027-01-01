#!/usr/bin/env bash
# API for the browser tests, on its own port and its own database.
# Playwright starts and stops this.
set -euo pipefail
cd "$(dirname "$0")/../backend"
uv run --quiet python tests/e2e_db.py prepare
export DATABASE_URL="${DATABASE_URL%/*}/mehmaan_test_e2e"
export WEB_ORIGIN="http://localhost:$E2E_WEB_PORT"
# One test machine plays every diner and every tablet.
export RATE_IP_PER_MIN=100000 RATE_LOGIN_IP_PER_MIN=1000 RATE_SCAN_IP_PER_MIN=1000
exec uv run --quiet uvicorn app.main:create_app --factory --host 127.0.0.1 \
  --port "$E2E_API_PORT" --timeout-graceful-shutdown 1
