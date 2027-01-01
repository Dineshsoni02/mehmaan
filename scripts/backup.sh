#!/usr/bin/env bash
# Writes the whole database to backups/, and deletes backups that are too old.
# Runs the tools inside the database container, so their version always fits.
set -euo pipefail
umask 077 # chats are in there as plain text
cd "$(dirname "$0")/.."
[ -n "${DATABASE_URL:-}" ] || { set -a; . ./.env; set +a; } # what is already set wins
name="${1:-$DB_NAME}"
folder="${BACKUP_DIR:-backups}"
# As long as the logs are kept, because those say whom to delete again after a restore.
keep_days="${BACKUP_KEEP_DAYS:-14}"
mkdir -p "$folder"
file="$folder/$name-$(date -u +%Y%m%dT%H%M%SZ).dump"
trap 'rm -f "$file.part"' EXIT
# The superuser, because row-level security hides the rows from everybody else.
docker compose exec -T db pg_dump --username=postgres --format=custom "$name" >"$file.part"
docker compose exec -T db pg_restore --list <"$file.part" >/dev/null # can it be read?
mv "$file.part" "$file"
find "$folder" -name "$name-*.dump" -mtime "+$keep_days" -delete
echo "$file"
