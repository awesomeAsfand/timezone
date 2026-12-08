#!/usr/bin/env bash
# Run a Django management command in production, on the Droplet:
#   scripts/manage.sh import_data
#   scripts/manage.sh release_wave --dry-run
#   scripts/manage.sh createsuperuser
#   scripts/manage.sh add_totp <username>
set -euo pipefail
cd "$(dirname "$0")/.."
exec docker compose -f docker-compose.prod.yml run --rm web python manage.py "$@"
