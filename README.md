# Time zone site

World clock, time zone converter and meeting planner, built with Django, PostgreSQL, Redis
and Docker. The full brief is in [BRIEF.md](BRIEF.md); choices and their reasons are in
[docs/decisions.md](docs/decisions.md).

Status: **Phase 1 (skeleton) done.** Sections marked *(coming)* are filled in by later phases.

## What you need

- Docker Desktop (with Docker Compose) and Git. Nothing else runs on your computer:
  Python, PostgreSQL, Redis and Tailwind all run in containers.
- Optional: `make`, for the short commands below. On Windows, install it with
  `winget install ezwinports.make`, then open a new terminal. Without it, type the full
  command shown next to each shortcut.

## Start the site locally

```sh
make up
```

Then open <http://localhost:8000>. The first run downloads images and takes a few minutes.

`make up` starts the database, Redis, the web server and the CSS watcher, waits until
they are healthy, and applies migrations. Edits to Python files and templates reload
automatically; the CSS rebuilds within a second of saving a template.

Settings come from `.env.example`. To change one locally, copy it to `.env` and edit
`.env` (never commit `.env`).

**Port 8000 already in use?** Put `WEB_PORT=8001` (or another free port) in `.env`, run
`make up` again, and open that port instead.

## Everyday commands

| Shortcut | Full command | What it does |
| --- | --- | --- |
| `make up` | `docker compose up -d --build --wait` then `docker compose exec web python manage.py migrate --noinput` | Start everything and migrate |
| `make down` | `docker compose down` | Stop everything (data is kept) |
| `make logs` | `docker compose logs -f web css` | Follow the web and CSS logs |
| `make test` | `docker compose run --rm web pytest` | Run the test suite |
| `make lint` | `docker compose run --rm --no-deps web ruff check .` and `... ruff format --check .` | Check code style |
| `make format` | `docker compose run --rm --no-deps web ruff format .` | Fix code style |
| `make audit` | `docker compose run --rm --no-deps web pip-audit -r requirements/base.txt` | Check packages for known vulnerabilities |
| `make migrate` | `docker compose run --rm web python manage.py migrate --noinput` | Apply migrations |
| `make makemigrations` | `docker compose run --rm web python manage.py makemigrations` | Create migrations after model changes |
| `make superuser` | `docker compose run --rm web python manage.py createsuperuser` | Create an admin login |
| `make shell` | `docker compose run --rm web python manage.py shell` | Django shell |
| `make dbshell` | `docker compose exec db psql -U timezone -d timezone` | Database shell |
| `make import-data` | *(coming in Phase 2)* | Download and import GeoNames and the data tables |
| `make e2e` | *(coming in Phase 3)* | Browser tests |

To wipe the local database and start fresh: `docker compose down -v`, then `make up`.

The admin is at <http://localhost:8000/admin/> locally. In production it moves to the
path in `DJANGO_ADMIN_URL`.

## Health check

`/healthz/` returns `200` with `{"status": "ok", ...}` when the database and cache both
answer, and `503` naming the failed part otherwise. Docker, the deploy job and uptime
monitoring all use it.

## Continuous integration

`.github/workflows/ci.yml` runs on every pull request and on pushes to `main` and
`staging`: lint, migration check, tests against PostgreSQL, Django's production
deploy checks, a vulnerability audit, and a production image build. Dependabot
(`.github/dependabot.yml`) proposes weekly updates, including `tzdata` (time zone rules).

## Project layout

```
config/            settings (base, local, test, production), URLs, WSGI
  env.py           reads settings from environment variables
accounts/          the custom user model (staff only at launch)
core/              health check, home page, site-wide template values
templates/         Django templates
assets/css/        Tailwind source; built into static/css/site.css
static/            static files (built CSS is not committed)
tests/             pytest tests
requirements/      base.txt (runtime), dev.txt (tests and tools)
docs/              decisions and logs
```

## Import data *(coming in Phase 2)*

## Deploy *(coming in Phase 6)*

## Roll back *(coming in Phase 6)*

## Back up and restore *(coming in Phase 6)*
