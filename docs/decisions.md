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

## Implementation choices (Phase 2)

- **No new packages.** Search uses PostgreSQL's `pg_trgm` through `django.contrib.postgres`
  (part of Django). `astral` (sunrise and sunset) will be added in Phase 4, where it is used.
- **Accents are removed in Python, not with PostgreSQL's `unaccent`.** The brief names the
  `unaccent` extension, but `unaccent()` cannot back an index directly. Each city stores a
  folded `search_text` (name, ASCII name, Latin-script alternate names, region, country),
  indexed with a trigram GIN index; the query is folded the same way. Same result, simpler
  and indexable.
- **Alternate names come from `cities15000` itself**, not the large `alternateNamesV2.zip`.
- **Search ranking** was tuned on the full import, not the sample: text similarity, plus 0.2
  per factor of ten in population, plus bonuses for an exact name (0.3), a name prefix (0.15),
  a hand-picked top city (0.25) and a typed region or country (0.6, "paris texas"). The
  trigram threshold is lowered to 0.5 for search queries only; queries under four letters use
  name prefixes only. 37 regression cases: `make check-search`. Every query tried took under
  40 ms on the full data.
- **Slug rule for shared names: the highest-ranked top city keeps the bare name.** The brief's
  example qualifies both Portlands; applied strictly, that would also turn London into
  `london-england`. So `london` is London, England and London, Ontario is `london-ontario`;
  Portland, Oregon (a top city) is `portland` and Portland, Maine is `portland-maine`. To
  qualify a top city anyway, give it a preferred slug in `data/top_cities.csv` before launch.
- **Top cities can have a preferred slug** (`new-york`, `cologne`), applied only when the city
  first gets a slug. Slugs never change afterwards.
- **Removed cities are kept.** A city that leaves GeoNames stays in the database, because a
  published page may use its slug.
- **Clock-change days.** A skipped local time (spring) moves forward by the size of the jump;
  a repeated local time (autumn) means the earlier instant. This matches JavaScript's
  Temporal "compatible" rule, so the server and the planner agree.
- **Rate limit** on the search API: 120 requests a minute per visitor IP, counted in Redis,
  without a package. The IP comes from a header the proxy sets (`CLIENT_IP_HEADER`).
- **Short codes for slot links are deferred to Phase 5**; slot links can use slugs until then.
- **Phase 6 note:** the `places` migration creates the `pg_trgm` extension, so the production
  database user must own the database (the default with the official PostgreSQL image).

## Data review (4 December 2026)

- Asfand approved the weekend table, abbreviations, abbreviation pairs, top cities and the
  wave-1 list as proposed.
- **AST has two equal meanings**, not a primary one: AST (UTC−4) – Atlantic and AST (UTC+3) –
  Arabia. In `data/abbreviations.csv` both rows are marked `shared`; pages with AST show both
  conversions side by side. Every ambiguous meaning uses the same label style on pages
  (`ZoneAbbreviation.label`).
