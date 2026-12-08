#!/bin/bash
# Database backups to DigitalOcean Spaces (S3-compatible), kept as:
#   daily/   one per night, the newest 14
#   weekly/  Sunday's nightly copy, the newest 8
#   manual/  before each deploy or restore, and on request, the newest 10
#
#   backup.sh schedule        run every night at BACKUP_TIME (UTC, default 02:30)
#   backup.sh run [kind]      back up now; kind: nightly or manual (default manual)
#   backup.sh list            list the backups
#   backup.sh fetch NAME DEST copy a backup (daily/..., or "latest") to DEST (- for stdout)
#   backup.sh health          healthy if the last nightly backup worked (Docker check)
#
# Settings (environment): DATABASE_URL, BACKUP_S3_ENDPOINT (fra1.digitaloceanspaces.com),
# BACKUP_S3_BUCKET, BACKUP_S3_ACCESS_KEY, BACKUP_S3_SECRET_KEY, optional BACKUP_PING_URL
# (a dead man's switch such as healthchecks.io, called after each nightly success), and
# BACKUP_REMOTE to write somewhere else (a local folder in tests). With no bucket set,
# backups are off: the schedule waits, and the health check passes.
set -euo pipefail

export RCLONE_CONFIG_SPACES_TYPE=s3
export RCLONE_CONFIG_SPACES_PROVIDER=DigitalOcean
export RCLONE_CONFIG_SPACES_ENDPOINT="${BACKUP_S3_ENDPOINT:-}"
export RCLONE_CONFIG_SPACES_ACCESS_KEY_ID="${BACKUP_S3_ACCESS_KEY:-}"
export RCLONE_CONFIG_SPACES_SECRET_ACCESS_KEY="${BACKUP_S3_SECRET_KEY:-}"
export RCLONE_CONFIG_SPACES_ACL=private
# The bucket exists already; a key limited to one bucket may not be allowed to check.
export RCLONE_CONFIG_SPACES_NO_CHECK_BUCKET=true
export RCLONE_CONFIG=/dev/null # no config file: everything is set above

REMOTE="${BACKUP_REMOTE:-spaces:${BACKUP_S3_BUCKET:-}/database}"
STATE=/tmp/backup-state
mkdir -p "$STATE"

log() { echo "$(date -u +%FT%TZ) backup: $*" >&2; }

configured() {
  [ -n "${BACKUP_REMOTE:-}" ] || [ -n "${BACKUP_S3_BUCKET:-}" ]
}

# Keep the newest $2 files in folder $1.
prune() {
  rclone lsf --files-only "$REMOTE/$1/" | sort | head -n "-$2" | while read -r name; do
    log "removing old $1/$name"
    rclone deletefile "$REMOTE/$1/$name"
  done
}

run() {
  local kind="${1:-manual}"
  if ! configured; then
    log "BACKUP_S3_BUCKET is not set; nothing backed up"
    return 1
  fi
  local stamp
  stamp="$(date -u +%Y-%m-%dT%H%M%SZ)"
  file="/tmp/timezone-$stamp.dump" # global: the EXIT trap removes it
  trap 'rm -f "$file"' EXIT

  log "dumping the database ($kind)"
  pg_dump --format=custom --no-owner --no-privileges --dbname="$DATABASE_URL" --file="$file"
  pg_restore --list "$file" >/dev/null # the file reads back
  log "dump is $(du -h "$file" | cut -f1)"

  if [ "$kind" = nightly ]; then
    rclone copyto "$file" "$REMOTE/daily/timezone-$stamp.dump"
    if [ "$(date -u +%u)" = 7 ]; then
      rclone copyto "$file" "$REMOTE/weekly/timezone-$stamp.dump"
    fi
    prune daily 14
    prune weekly 8
    date -u +%s >"$STATE/last-success"
    if [ -n "${BACKUP_PING_URL:-}" ]; then
      curl -fsS -m 10 --retry 3 -o /dev/null "$BACKUP_PING_URL" || log "ping failed"
    fi
  else
    rclone copyto "$file" "$REMOTE/manual/timezone-$stamp.dump"
    prune manual 10
  fi
  log "done ($kind): timezone-$stamp.dump"
}

schedule() {
  if ! configured; then
    log "backups are off (BACKUP_S3_BUCKET is empty); this container just waits"
    exec sleep infinity
  fi
  local at="${BACKUP_TIME:-02:30}"
  date -u +%s >"$STATE/started"
  log "nightly backups at $at UTC"
  while true; do
    local now next
    now="$(date -u +%s)"
    next="$(date -u -d "today $at" +%s)"
    [ "$next" -gt "$now" ] || next="$(date -u -d "tomorrow $at" +%s)"
    sleep "$((next - now))"
    # A separate process, so that `set -e` stops a failing backup half way.
    if "$0" run nightly; then rm -f "$STATE/failed"; else touch "$STATE/failed"; log "FAILED"; fi
  done
}

health() {
  # Unhealthy after a failed night, or when no backup has worked for 26 hours.
  configured || exit 0 # backups are off: nothing to check
  [ ! -e "$STATE/failed" ] || exit 1
  local since
  since="$(cat "$STATE/last-success" 2>/dev/null || cat "$STATE/started" 2>/dev/null || echo 0)"
  [ "$(($(date -u +%s) - since))" -lt $((26 * 3600)) ]
}

latest() {
  rclone lsf --files-only -R "$REMOTE/" | awk -F/ '{print $NF "\t" $0}' | sort | tail -n 1 | cut -f2
}

case "${1:-}" in
  schedule) schedule ;;
  run) run "${2:-manual}" ;;
  list) rclone lsl "$REMOTE/" | sort -k4 ;;
  fetch)
    name="${2:?name of the backup, or latest}"
    [ "$name" != latest ] || name="$(latest)"
    [ -n "$name" ] || { log "no backups found"; exit 1; }
    dest="${3:?destination file, or - for standard output}"
    if [ "$dest" = - ]; then rclone cat "$REMOTE/$name"; else rclone copyto "$REMOTE/$name" "$dest"; fi
    log "fetched $name"
    ;;
  health) health ;;
  *)
    sed -n '2,17p' "$0"
    exit 2
    ;;
esac
