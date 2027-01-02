#!/usr/bin/env bash
# Start everything for local development: database, migrations, API, worker and web.
# Ctrl+C stops the app processes this script started. The database keeps running
# until `make stop`.
#
# PROTOTYPE=1 (`make prototype`): the built app instead of the development server, with sample
# data, and open to other devices on the same Wi-Fi so that real phones can scan the codes.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "No .env yet. Run: make setup"; exit 1; }
set -a; . ./.env; set +a

# The start page with table links and demo sign-in. The API refuses it on a public address.
export DEMO_MODE="${DEMO_MODE:-true}"
export DEMO_KEY_FILE="$PWD/.demo-key"
listen=127.0.0.1
if [ "${PROTOTYPE:-}" = 1 ]; then
  address="${LAN_ADDRESS:-$(python3 scripts/lan_address.py)}"
  if [ -n "$address" ]; then
    listen=0.0.0.0
    export WEB_ORIGIN="http://$address:$WEB_PORT"
  else
    echo "No Wi-Fi or network address found, so only this computer can open the app."
  fi
fi
for port in "$WEB_PORT" "$API_PORT"; do
  if python3 -c "import socket,sys; s=socket.socket(); s.settimeout(1); sys.exit(s.connect_ex(('127.0.0.1', $port)))"; then
    echo "Port $port is in use. Is mehmaan already running in another window? Stop it there with Ctrl+C."
    exit 1
  fi
done

pids=()
cleanup() {
  trap - EXIT INT TERM
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

docker compose up -d --wait db
(cd backend && uv run --quiet alembic upgrade head && uv run --quiet python -m app.cli seed)
if [ "${PROTOTYPE:-}" = 1 ]; then
  (cd backend && uv run --quiet python tests/demo_data.py)
  echo "Building the web app, about a minute..."
  export NEXT_DIST_DIR=.next-prototype NEXT_TELEMETRY_DISABLED=1
  (cd web && node node_modules/next/dist/bin/next build >/dev/null)
fi

(cd backend && RELOAD="$([ "${PROTOTYPE:-}" = 1 ] || echo 1)" exec uv run --quiet python -m app.server) &
pids+=($!)
(cd backend && exec uv run --quiet python -m app.worker) &
pids+=($!)
# The first page asks the API, so wait for it. The loop below notices if it never comes.
for _ in $(seq 60); do curl -sf -o /dev/null "http://127.0.0.1:$API_PORT/readyz" && break; sleep 0.5; done
mode=dev; [ "${PROTOTYPE:-}" = 1 ] && mode=start
(cd web && exec node node_modules/next/dist/bin/next "$mode" --hostname "$listen" --port "$WEB_PORT") &
pids+=($!)

echo
echo "  mehmaan is starting. Open this on the computer:  http://localhost:$WEB_PORT"
if [ "$listen" = 0.0.0.0 ]; then
  echo "  On phones on the same Wi-Fi:                     $WEB_ORIGIN"
  echo "  Everyone on this Wi-Fi can open the demo and its made-up accounts while it runs."
fi
echo
# Stop everything if any process dies, instead of running half a system.
while true; do
  for pid in "${pids[@]}"; do
    kill -0 "$pid" 2>/dev/null || { echo "A process stopped; shutting down."; exit 1; }
  done
  sleep 1
done
