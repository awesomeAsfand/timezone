# Short commands for everyday work. Each line shows the full command it runs, so the
# same thing can be typed by hand where make is not installed (see README.md).

COMPOSE := docker compose
RUN := $(COMPOSE) run --rm web
RUN_NODEPS := $(COMPOSE) run --rm --no-deps web

.PHONY: help up down build logs migrate makemigrations superuser shell bash dbshell \
        import-data import-sample load-tables check-search test e2e og-images favicon lint format audit

help:
	@echo "make up | down | build | logs | migrate | makemigrations | superuser"
	@echo "make import-data | import-sample | load-tables | check-search"
	@echo "make shell | bash | dbshell | test | e2e | og-images | favicon | lint | format | audit"

up:
	$(COMPOSE) up -d --build --wait
	$(COMPOSE) exec web python manage.py migrate --noinput

down:
	$(COMPOSE) down

build:
	$(COMPOSE) build

logs:
	$(COMPOSE) logs -f web css

migrate:
	$(RUN) python manage.py migrate --noinput

makemigrations:
	$(RUN) python manage.py makemigrations

superuser:
	$(RUN) python manage.py createsuperuser

shell:
	$(RUN) python manage.py shell

bash:
	$(RUN) bash

dbshell:
	$(COMPOSE) exec db psql -U timezone -d timezone

import-data:
	$(RUN) python manage.py import_data

import-sample:
	$(RUN) python manage.py import_data --sample

load-tables:
	$(RUN) python manage.py load_tables

test:
	$(RUN) pytest

e2e:
	$(COMPOSE) --profile e2e run --rm --build e2e pytest e2e -p no:cacheprovider

favicon:
	$(COMPOSE) --profile e2e run --rm --no-deps e2e python scripts/favicon.py

og-images:
	$(COMPOSE) --profile e2e run --rm --no-deps e2e python scripts/og_images.py

lint:
	$(RUN_NODEPS) ruff check .
	$(RUN_NODEPS) ruff format --check .

format:
	$(RUN_NODEPS) ruff check --fix .
	$(RUN_NODEPS) ruff format .

audit:
	$(RUN_NODEPS) pip-audit -r requirements/base.txt

check-search:
	$(RUN) python manage.py check_search
