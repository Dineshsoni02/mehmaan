#!/usr/bin/env bash
# Start everything for local development: database, migrations, API, worker and web.
# Ctrl+C stops the app processes this script started. The database keeps running
# until `make stop`.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "No .env yet. Run: make setup"; exit 1; }
set -a; . ./.env; set +a

pids=()
cleanup() {
  trap - EXIT INT TERM
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

docker compose up -d --wait db
(cd backend && uv run --quiet alembic upgrade head && uv run --quiet python -m app.cli seed)

(cd backend && exec uv run --quiet uvicorn app.main:create_app --factory \
  --host 127.0.0.1 --port "$API_PORT" --reload --reload-dir src --timeout-graceful-shutdown 2) &
pids+=($!)
(cd backend && exec uv run --quiet python -m app.worker) &
pids+=($!)
(cd web && exec node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port "$WEB_PORT") &
pids+=($!)

echo "mehmaan is starting: $WEB_ORIGIN (API on port $API_PORT)"
# Stop everything if any process dies, instead of running half a system.
while true; do
  for pid in "${pids[@]}"; do
    kill -0 "$pid" 2>/dev/null || { echo "A process stopped; shutting down."; exit 1; }
  done
  sleep 1
done
