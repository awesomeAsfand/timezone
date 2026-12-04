# Decisions

Dated record of choices made for this project and the reason for each.

## Phase 0 answers (4 December 2026)

| Question | Decision |
| --- | --- |
| Frontend | Option 1: Django templates, Tailwind CSS (standalone CLI, no Node.js), plain JavaScript modules |
| Consent banner | Shown to every visitor |
| Sentry | Not added |
| Main address | The bare domain (`example.com`); `www` redirects to it |
| AI training crawlers (GPTBot, ClaudeBot, Google-Extended, CCBot) | Allowed |
| Brand name and `/llms.txt` | Ask again before Phase 4 |
| Droplet | 2 GB; staging is started only when needed |

## Versions (checked 4 December 2026)

| Part | Version | Note |
| --- | --- | --- |
| Python | 3.13 | Supported by Django 5.2; the brief asks for 3.12 or newer |
| Django | 5.2.20 (LTS) | 5.2 is supported until April 2028. 6.2 LTS is due April 2027: plan the upgrade for mid-2027. From 2028 Django makes one release a year and drops the LTS label. |
| PostgreSQL | 18 | 19 was released on 19 November 2026; 18 is chosen for maturity. Moving to 19 later is a dump and restore. |
| Redis | 8 | |
| Tailwind CSS | 4.3.5 | Standalone CLI, downloaded and checksum-verified in the Dockerfile |
| GeoNames | CC BY 4.0 | Attribution in the footer of every page (and on About, Phase 4) |
| Droplet price | 2 GB / 1 vCPU / 50 GB about $12 a month | From third-party price lists; check DigitalOcean's page before buying |

## Dependencies

Every package and the reason it is here.

### Runtime (`requirements/base.txt`)

- **Django**: the web framework the brief fixes.
- **psycopg[binary]**: the PostgreSQL driver Django uses.
- **dj-database-url**: reads the database settings from one `DATABASE_URL` variable.
- **redis**: the client Django's built-in Redis cache backend needs.
- **gunicorn**: runs Django in production.
- **whitenoise**: serves CSS and JavaScript from Django with long cache headers.
- **tzdata**: pinned IANA time zone rules for `zoneinfo`, updated by Dependabot.

### Development and CI (`requirements/dev.txt`)

- **pytest, pytest-django**: the test runner the brief fixes.
- **ruff**: linting and formatting.
- **pip-audit**: checks the runtime packages for known vulnerabilities.

### Not Python packages

- **Tailwind CSS standalone CLI**: builds the CSS without Node.js (frontend option 1).

## Implementation choices (Phase 1)

- **One Dockerfile with targets.** `tailwind` builds the CSS and is also the local CSS watcher; `dev` adds test and lint tools for local work; `production` runs Gunicorn. All share the same Python base and runtime dependencies.
- **Static files are collected when the image is built**, not on the server. Every container started from one image then serves the same files, and the deploy step only needs to run migrations.
- **`/healthz/` is answered by a middleware that runs first.** Docker and the deploy job call it as `http://localhost`, which production's host check and HTTPS redirect would otherwise refuse. It checks the database and the cache, and returns 503 if either fails.
- **The local database has no port published to your computer.** Only the containers reach it; use `make dbshell`. This also avoids clashing with a PostgreSQL already installed on the machine.
- **The local web port is configurable** (`WEB_PORT`, default 8000), for machines where 8000 is taken.
- **HSTS preload stays off.** Turning it on is hard to undo; it needs Asfand's explicit yes (`DJANGO_HSTS_PRELOAD=true`).
- **Tests use an in-memory cache** and the real PostgreSQL database.
