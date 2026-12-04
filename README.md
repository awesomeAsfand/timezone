# Time zone site

World clock, time zone converter and meeting planner, built with Django, PostgreSQL, Redis
and Docker. The full brief is in [BRIEF.md](BRIEF.md); choices and their reasons are in
[docs/decisions.md](docs/decisions.md).

Status: **Phase 3 (planner) done. Phase 4 (pages and SEO) next.** Sections marked *(coming)* are filled in by later phases.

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

Then load city data and open <http://localhost:8000>:

```sh
make import-sample   # 150 cities, a few seconds; enough to develop with
make import-data     # or: every city in GeoNames (about 34,000), under a minute
```

The first run downloads images and takes a few minutes.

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
| `make import-data` | `docker compose run --rm web python manage.py import_data` | Download (or reuse cached) GeoNames files, import every city, load the data tables |
| `make import-sample` | `docker compose run --rm web python manage.py import_data --sample` | The same, with the 150-city sample in `data/sample/` |
| `make load-tables` | `docker compose run --rm web python manage.py load_tables` | Reload the tables in `data/` after editing one |
| `make check-search` | `docker compose run --rm web python manage.py check_search` | After a full import: check that 37 known searches rank the right city first |
| `make e2e` | `docker compose --profile e2e run --rm --build e2e pytest e2e -p no:cacheprovider` | Browser tests in a headless Chromium (the first run builds the image, a few minutes) |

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
deploy checks, a vulnerability audit, the browser tests, and a production image build. Dependabot
(`.github/dependabot.yml`) proposes weekly updates, including `tzdata` (time zone rules).

## Project layout

```
config/            settings (base, local, test, production), URLs, WSGI
  env.py           reads settings from environment variables
accounts/          the custom user model (staff only at launch)
core/              health check, home and planner pages, rate limiting
places/            countries, regions, cities, weekends, importers, city search API
zones/             time maths (timemath.py), zone abbreviations, /api/zones/
data/              reviewed data tables (CSV) and the 150-city sample
templates/         Django templates
assets/css/        Tailwind source; built into static/css/site.css
static/js/planner/ the meeting planner (plain ES modules, no build step)
static/            static files (built CSS is not committed)
tests/             pytest tests; tests/fixtures/time_cases.json is shared with the planner
e2e/               browser tests (Playwright): planner, accessibility, the shared fixture in JS
requirements/      base.txt (runtime), dev.txt (tests and tools), e2e.txt (browser tests)
docs/              decisions and logs
```

## Import data

Five datasets drive the site; [docs/data-sources.md](docs/data-sources.md) explains each.

| Dataset | File | Loaded by |
| --- | --- | --- |
| Countries, regions, cities | GeoNames, downloaded | `make import-data` |
| Weekend days | `data/weekends.csv` | `make load-tables` |
| Zone abbreviations | `data/abbreviations.csv` | `make load-tables` |
| Zone-pair pages | `data/abbreviation_pairs.csv` | `make load-tables` |
| Top cities | `data/top_cities.csv` | `make load-tables` |

Every import can be run again safely: it updates rows instead of duplicating them.
GeoNames files are cached for a week in the `downloads` Docker volume; add `--refresh` to
`import_data` to download them again.

**Editing a table.** Edit the CSV, run `make load-tables`, then `make test`. A bad row stops
the load and names the line. Abbreviation offsets are checked against tzdata, so a wrong
offset cannot load. Log each change in [docs/data-log.md](docs/data-log.md).

**Slugs never change.** A city gets its slug the first time it is imported and keeps it.
To try different slug rules before launch, run
`docker compose run --rm web python manage.py assign_slugs --reset` (development only).

**City search API.** `GET /api/cities/?q=sao paulo&limit=10` returns JSON, biggest and
closest matches first. It ignores accents, tolerates typos, matches alternate names
(Bombay finds Mumbai) and is limited to 120 requests a minute per visitor.
Ranking mixes text similarity, population, exact-name matches, the hand-picked top cities
and typed qualifiers ("portland maine"). After changing it, run `make check-search` on the
full import; the cases are in `tests/fixtures/search_cases.json`.

## The meeting planner

`/meeting-planner/` (and, for now, the home page) shows the planner. Its code is in
`static/js/planner/`, its HTML in `templates/planner/_planner.html`, its styles in
`assets/css/site.css` under `.pl`. The city list lives in the address
(`/meeting-planner/#karachi,london,new-york`) and in the browser's local storage, with the
clock format and any city's changed hours or weekend days.

It uses three JSON endpoints, none of them indexed:

| Endpoint | Returns |
| --- | --- |
| `GET /api/cities/?q=nyc` | Matching cities with their time zone and weekend days. Zone abbreviations ("pst") return the zone's top city with the meaning used. |
| `GET /api/cities/lookup/?slugs=london,dubai&tz=Asia/Karachi` | Those cities in order, and the city to start from for a visitor's time zone |
| `GET /api/zones/?tz=Asia/Karachi,Europe/London&from=2026-12-01&to=2027-12-31` | Each zone's offset and clock changes in that range (at most 800 days), from the server's tzdata |

The planner trusts `/api/zones/` over the browser's own rules, and says under the planner
which it used. **Testing a change:** `make test` for the Python side, then `make e2e`, which
also runs the planner's JavaScript against `tests/fixtures/time_cases.json`. After editing
the planner, look at it in light and dark mode and at phone width.

## Deploy *(coming in Phase 6)*

## Roll back *(coming in Phase 6)*

## Back up and restore *(coming in Phase 6)*
