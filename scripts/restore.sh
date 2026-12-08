#!/usr/bin/env bash
# Replace a database with a backup (a pg_dump file made by deploy/backup/backup.sh).
#
#   scripts/restore.sh local <file.dump>           into the local Docker setup
#   scripts/restore.sh production <file.dump>      on the Droplet, in /srv/timezone
#   scripts/restore.sh production latest           the newest backup in Spaces (if on)
#   scripts/restore.sh production daily/timezone-2026-12-08T023000Z.dump
#
# Production first saves the current database (to Spaces when backups are on, otherwise to
# restore/ on the Droplet), so a restore can itself be undone.
# The site is stopped while the database is replaced; the cache is emptied afterwards.
# Add --yes to skip the question.
set -euo pipefail

cd "$(dirname "$0")/.."
where="${1:-}"
source="${2:-}"
answer="${3:-}"

case "$where" in
  local) COMPOSE=(docker compose) ;;
  production) COMPOSE=(docker compose -f docker-compose.prod.yml) ;;
  *)
    sed -n '2,12p' "$0"
    exit 2
    ;;
esac
[ -n "$source" ] || { sed -n '2,12p' "$0"; exit 2; }

log() { echo "==> $*"; }

if [ -f "$source" ]; then
  file="$source"
elif [ "$where" = production ]; then
  mkdir -p restore
  file="restore/$(basename "$source" .dump).dump"
  log "Fetching $source from Spaces into $file"
  # Streamed out of the container, so no folder is shared with it.
  "${COMPOSE[@]}" run --rm -T backup backup.sh fetch "$source" - >"$file"
  [ -s "$file" ] || { echo "The backup came back empty." >&2; exit 1; }
else
  echo "No such file: $source" >&2
  exit 1
fi

if [ "$answer" != --yes ]; then
  read -r -p "Replace the $where database with $file? Type yes: " reply
  [ "$reply" = yes ] || { echo "Nothing changed."; exit 1; }
fi

if [ "$where" = production ]; then
  if grep -qE '^BACKUP_S3_BUCKET=.+' .env; then
    log "Backing up the current database first"
    "${COMPOSE[@]}" run --rm backup backup.sh run manual
  else
    mkdir -p restore
    before="restore/before-restore-$(date -u +%Y-%m-%dT%H%M%SZ).dump"
    log "Saving the current database first, to $before"
    "${COMPOSE[@]}" exec -T db pg_dump -U timezone --format=custom timezone >"$before"
  fi
fi

log "Stopping the site"
"${COMPOSE[@]}" stop web
[ "$where" = local ] || "${COMPOSE[@]}" stop backup

log "Restoring"
"${COMPOSE[@]}" cp "$file" db:/tmp/restore.dump
"${COMPOSE[@]}" exec -T db sh -c '
  set -e
  dropdb -U timezone --if-exists --force timezone
  createdb -U timezone -O timezone timezone
  pg_restore -U timezone -d timezone --no-owner --no-privileges --exit-on-error /tmp/restore.dump
  rm /tmp/restore.dump'

log "Emptying the cache"
"${COMPOSE[@]}" exec -T redis redis-cli FLUSHALL >/dev/null

log "Starting the site"
if [ "$where" = production ]; then
  "${COMPOSE[@]}" up -d --wait
else
  "${COMPOSE[@]}" up -d --wait web
fi
"${COMPOSE[@]}" exec -T web python manage.py migrate --noinput
log "Restored $file"
