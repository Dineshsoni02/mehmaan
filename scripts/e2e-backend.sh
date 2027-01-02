#!/usr/bin/env bash
# API and worker for the browser tests, on their own port and its own database.
# Playwright starts and stops this.
set -euo pipefail
cd "$(dirname "$0")/../backend"
uv run --quiet python tests/e2e_db.py prepare
export DATABASE_URL="${DATABASE_URL%/*}/mehmaan_test_e2e"
export WEB_ORIGIN="http://localhost:$E2E_WEB_PORT"
# One test machine plays every diner and every tablet.
export RATE_IP_PER_MIN=100000 RATE_LOGIN_IP_PER_MIN=1000 RATE_SCAN_IP_PER_MIN=1000 RATE_CHAT_IP_PER_MIN=10000
# The start page of the demo, with its own restaurant.
export DEMO_MODE=true
OWNER_DATABASE_URL="${OWNER_DATABASE_URL%/*}/mehmaan_test_e2e" uv run --quiet python -m app.cli seed
# No key is used here, even if .env has one, and no search model is needed.
export ANTHROPIC_API_KEY= GEMINI_API_KEY= DEMO_KEY_FILE= SEARCH_MODEL_DIR=

# uv passes signals on, and both stop when this script is stopped.
uv run --quiet python -m app.worker & worker=$!
uv run --quiet python tests/e2e_server.py & api=$!
trap 'kill $worker $api 2>/dev/null || true; wait; exit 0' TERM INT EXIT
wait $api
