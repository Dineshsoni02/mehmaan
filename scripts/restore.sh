#!/usr/bin/env bash
# restore.sh FILE NAME: puts a backup into a NEW database. Never touches an existing one.
set -euo pipefail
cd "$(dirname "$0")/.."
[ $# = 2 ] && [ -f "$1" ] || { echo "usage: restore.sh FILE NEW_DATABASE" >&2; exit 2; }
file="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")" name="$2"
[[ "$name" =~ ^[a-z][a-z0-9_]{0,62}$ ]] || { echo "not a database name: $name" >&2; exit 2; }
[ -n "${DATABASE_URL:-}" ] || { set -a; . ./.env; set +a; } # what is already set wins
psql() { docker compose exec -T db psql --username=postgres --no-psqlrc --tuples-only --no-align "$@"; }
if [ -n "$(psql --command="SELECT 1 FROM pg_database WHERE datname = '$name'")" ]; then
  echo "$name exists. Choose a new name; nothing was changed." >&2
  exit 1
fi
export OWNER_DATABASE_URL="${OWNER_DATABASE_URL%/*}/$name" DATABASE_URL="${DATABASE_URL%/*}/$name"
cd backend
uv run --quiet python -m app.cli bootstrap # the roles, which a dump does not hold
docker compose exec -T db pg_restore --username=postgres --dbname="$name" \
  --exit-on-error --single-transaction <"$file"
uv run --quiet alembic upgrade head # the backup may be older than the code
uv run --quiet python -m app.cli check-key
echo "$name is ready. Before anybody uses it: repeat the deletions, see docs/RUNBOOK.md."
