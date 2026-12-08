#!/usr/bin/env bash
# Deploy, roll back and inspect production. Runs on the Droplet, in /srv/timezone, as the
# deploy user. The deploy workflow calls `deploy.sh <tag>` after the tests pass.
#
#   scripts/deploy.sh <tag>     deploy image <tag> (a git commit hash)
#   scripts/deploy.sh rollback  go back to the image deployed before the current one
#   scripts/deploy.sh status    the current tag, recent deploys and the containers
#
# A deploy: pulls the image, backs up the database, runs migrations, restarts the site and
# checks /healthz/ through Caddy. If the check fails within 60 seconds, the previous image
# is put back and the deploy fails. (Migrations are not undone; keep them backwards
# compatible: add columns and tables first, remove them a release later.)
set -euo pipefail

cd "$(dirname "$0")/.."
COMPOSE=(docker compose -f docker-compose.prod.yml)
HISTORY=.deploy-history # one tag per line, the live one last
KEEP_IMAGES=5

log() { echo "==> $*"; }

setting() { { grep -E "^$1=" .env 2>/dev/null || true; } | tail -n 1 | cut -d= -f2-; }

current_tag() { setting IMAGE_TAG; }

previous_tag() {
  [ -f "$HISTORY" ] || return 0
  tail -n 2 "$HISTORY" | head -n 1 | grep -v "^$(current_tag)$" || true
}

set_tag() {
  local tmp
  tmp="$(mktemp .env.XXXX)"
  grep -v '^IMAGE_TAG=' .env >"$tmp" || true
  echo "IMAGE_TAG=$1" >>"$tmp"
  chmod 600 "$tmp"
  mv "$tmp" .env
}

# A new .env from the deploy job replaces the old one; IMAGE_TAG is kept.
take_new_env() {
  [ -f .env.new ] || return 0
  local tag=""
  [ -f .env ] && tag="$(current_tag)"
  mv .env.new .env
  chmod 600 .env
  [ -z "$tag" ] || set_tag "$tag"
}

healthy() {
  local domain
  domain="$(setting SITE_DOMAIN)"
  for _ in $(seq 1 30); do
    if curl -fsS -o /dev/null -m 5 -k --resolve "$domain:443:127.0.0.1" \
      "https://$domain/healthz/"; then
      return 0
    fi
    sleep 2
  done
  return 1
}

# Problems show in the health check that follows, which decides what happens next.
start() {
  "${COMPOSE[@]}" up -d --remove-orphans || log "docker compose up reported a problem"
}

prune_images() {
  local image keep
  image="$(setting IMAGE)"
  keep="$(tail -n "$KEEP_IMAGES" "$HISTORY")"
  docker image ls "$image" --format '{{.Tag}}' | while read -r tag; do
    grep -qx "$tag" <<<"$keep" || docker image rm "$image:$tag" >/dev/null || true
  done
  docker image prune -f >/dev/null
}

deploy() {
  local tag="$1" previous
  take_new_env
  previous="$(current_tag)"
  log "Deploying $tag (live: ${previous:-none})"

  IMAGE_TAG="$tag" "${COMPOSE[@]}" pull web
  IMAGE_TAG="$tag" "${COMPOSE[@]}" build --pull backup
  IMAGE_TAG="$tag" "${COMPOSE[@]}" up -d --wait db redis

  if [ -n "$previous" ] && [ -n "$(setting BACKUP_S3_BUCKET)" ]; then
    log "Backing up the database"
    IMAGE_TAG="$tag" "${COMPOSE[@]}" run --rm backup backup.sh run manual
  else
    log "No database backup (first deploy, or BACKUP_S3_BUCKET not set)"
  fi

  log "Migrating"
  IMAGE_TAG="$tag" "${COMPOSE[@]}" run --rm web python manage.py migrate --noinput

  set_tag "$tag"
  start
  if healthy; then
    echo "$tag" >>"$HISTORY"
    prune_images
    log "Live: $tag"
  else
    log "/healthz/ did not answer 200 within 60 seconds"
    "${COMPOSE[@]}" logs --tail 50 web caddy || true
    if [ -n "$previous" ]; then
      log "Putting $previous back"
      set_tag "$previous"
      start
    fi
    exit 1
  fi
}

rollback() {
  local current target
  current="$(current_tag)"
  target="$(previous_tag)"
  if [ -z "$target" ]; then
    echo "No earlier deploy to go back to (see $HISTORY)." >&2
    exit 1
  fi
  log "Rolling back from $current to $target"
  set_tag "$target"
  start
  if healthy; then
    # The bad release leaves the history, so a second rollback goes one further back.
    sed -i '$d' "$HISTORY"
    log "Live: $target"
  else
    log "/healthz/ failed on $target as well; check: ${COMPOSE[*]} logs web"
    exit 1
  fi
}

status() {
  echo "Live tag: $(current_tag)"
  echo "Recent deploys (oldest first):"
  tail -n 5 "$HISTORY" 2>/dev/null | sed 's/^/  /'
  "${COMPOSE[@]}" ps
}

case "${1:-}" in
  "" | -h | --help) sed -n '2,13p' "$0" ;;
  rollback) rollback ;;
  status) status ;;
  *) deploy "$1" ;;
esac
