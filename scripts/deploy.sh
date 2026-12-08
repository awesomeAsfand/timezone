#!/usr/bin/env bash
# Deploy, roll back and inspect production. Run it on the Droplet, in /srv/timezone (a clone
# of the GitHub repository), as the deploy user:
#
#   scripts/deploy.sh           pull the latest main from GitHub and deploy it
#   scripts/deploy.sh rollback  go back to the release deployed before the current one
#   scripts/deploy.sh status    the live release, recent deploys and the containers
#
# A deploy: git pull, builds the image here (tagged with the commit), backs up the database
# when backups are on, runs migrations, restarts the site and checks /healthz/ through
# Caddy. If the check fails within 60 seconds, the previous release is put back and the
# deploy fails. (Migrations are not undone; keep them backwards compatible: add columns and
# tables first, remove them a release later.)
set -euo pipefail

cd "$(dirname "$0")/.."
COMPOSE=(docker compose -f docker-compose.prod.yml)
HISTORY=.deploy-history # one tag per line, the live one last
KEEP_IMAGES=5
IMAGE=worldtimetally-web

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

healthy() {
  local domain
  domain="$(setting SITE_DOMAIN)"
  for _ in $(seq 1 30); do
    if curl -fs -o /dev/null -m 5 -k --resolve "$domain:443:127.0.0.1" \
      "https://$domain/healthz/"; then
      return 0
    fi
    sleep 2
  done
  return 1
}

# Problems show in the health check that follows, which decides what happens next. Never
# builds: a missing image must fail, not be rebuilt from whatever code is checked out.
start() {
  "${COMPOSE[@]}" up -d --no-build --remove-orphans ||
    log "docker compose up reported a problem"
}

prune_images() {
  local keep
  keep="$(tail -n "$KEEP_IMAGES" "$HISTORY")"
  docker image ls "$IMAGE" --format '{{.Tag}}' | while read -r tag; do
    grep -qx "$tag" <<<"$keep" || docker image rm "$IMAGE:$tag" >/dev/null 2>&1 || true
  done
  docker image prune -f >/dev/null
  docker builder prune -f --filter until=168h >/dev/null || true
}

preflight() {
  [ -f .env ] || { echo "No .env here; see deploy/production.env.example." >&2; exit 1; }
  [ -s certs/origin.pem ] && [ -s certs/origin.key ] ||
    { echo "Put the Cloudflare Origin Certificate in certs/origin.pem and .key." >&2; exit 1; }
}

deploy() {
  local tag previous
  preflight
  tag="$(git rev-parse --short=12 HEAD)"
  previous="$(current_tag)"
  log "Deploying $tag: $(git log -1 --format=%s) (live: ${previous:-none})"

  IMAGE_TAG="$tag" "${COMPOSE[@]}" build --pull web backup
  IMAGE_TAG="$tag" "${COMPOSE[@]}" up -d --wait db redis

  if [ -n "$previous" ] && [ -n "$(setting BACKUP_S3_BUCKET)" ]; then
    log "Backing up the database"
    IMAGE_TAG="$tag" "${COMPOSE[@]}" run --rm backup backup.sh run manual
  fi

  log "Migrating"
  IMAGE_TAG="$tag" "${COMPOSE[@]}" run --rm web python manage.py migrate --noinput

  set_tag "$tag"
  start
  if healthy; then
    [ "$(tail -n 1 "$HISTORY" 2>/dev/null)" = "$tag" ] || echo "$tag" >>"$HISTORY"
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
    log "Live: $target (this folder still holds the newer code;"
    log "the next scripts/deploy.sh deploys the latest main again)"
  else
    log "/healthz/ failed on $target as well; check: ${COMPOSE[*]} logs web"
    exit 1
  fi
}

status() {
  echo "Live release: $(current_tag)"
  echo "Recent deploys (oldest first):"
  tail -n 5 "$HISTORY" 2>/dev/null | sed 's/^/  /'
  "${COMPOSE[@]}" ps
}

case "${1:-}" in
  "")
    log "Pulling main from GitHub"
    git pull --ff-only origin main
    # Run the script as just pulled, not the copy bash is reading now.
    exec "$0" --pulled
    ;;
  --pulled) deploy ;;
  rollback) rollback ;;
  status) status ;;
  *) sed -n '2,13p' "$0" ;;
esac
