# Time zone site

World clock, time zone converter and meeting planner, built with Django, PostgreSQL, Redis
and Docker. The full brief is in [BRIEF.md](BRIEF.md); choices and their reasons are in
[docs/decisions.md](docs/decisions.md).

Status: **Phases 1–5 done, plus the hour grid redesign (1a). Phase 6 (production) built and rehearsed locally; waiting for the server setup checklist before the first deploy.** The site will live at <https://www.worldtimetally.com>. Sections marked *(coming)* are filled in by later phases.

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
| `make og-images` | `docker compose --profile e2e run --rm --no-deps e2e python scripts/og_images.py` | Redraw the social preview images in `static/og/` |

To wipe the local database and start fresh: `docker compose down -v`, then `make up`.

The admin is at <http://localhost:8000/admin/> locally. In production it moves to the
path in `DJANGO_ADMIN_URL`.

## Health check

`/healthz/` returns `200` with `{"status": "ok", ...}` when the database and cache both
answer, and `503` naming the failed part otherwise. Docker, the deploy job and uptime
monitoring all use it.

## Continuous integration

`.github/workflows/ci.yml` runs on every pull request, and before every deploy from `main`
(`deploy.yml` calls it): lint, migration check, tests against PostgreSQL, Django's production
deploy checks, a vulnerability audit, the browser tests, a production image build, and checks of the
production files (Caddy config, Compose file, backup image, shellcheck). Dependabot
(`.github/dependabot.yml`) proposes weekly updates, including `tzdata` (time zone rules).

## Project layout

```
config/            settings (base, local, test, production), URLs, WSGI
  env.py           reads settings from environment variables
accounts/          the custom user model (staff only at launch)
core/              health check, rate limiting
pages/             every public page: city, pair, zone-pair and static pages, sitemaps,
                   robots.txt, llms.txt, publishing waves (Page model), page cache,
                   slot links, .ics files and the widget (extras.py, share.py)
places/            countries, regions, cities, weekends, importers, city search API
zones/             time maths (timemath.py), zone abbreviations, /api/zones/
data/              reviewed data tables (CSV) and the 150-city sample
templates/         Django templates
assets/css/        Tailwind source; built into static/css/site.css
static/js/planner/ the meeting planner (plain ES modules, no build step)
static/js/clock.js live clocks on city and pair pages and in the widget
static/js/consent.js GA4 behind the cookie banner (only when GA4_MEASUREMENT_ID is set)
static/js/widget.js the widget builder on /widget/
static/og/         social preview images, one per page type (make og-images)
scripts/           server scripts (provision, deploy, restore, ...) and og_images.py
deploy/            production: Caddy settings, the backup image, the settings template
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

`/meeting-planner/` and the home page show the planner; each city-pair page embeds it with
its two cities (that copy does not save its list or change the address). Its code is in
`static/js/planner/`, its HTML in `templates/planner/_planner.html`, its styles in
`assets/css/site.css` under `.pl`. The city list lives in the address
(`/meeting-planner/#karachi,london,new-york`) and in the browser's local storage, with the
clock format and any city's changed hours or weekend days.

It uses three JSON endpoints, none of them indexed:

| Endpoint | Returns |
| --- | --- |
| `GET /api/cities/?q=nyc` | Matching cities with their time zone and weekend days. A zone abbreviation ("pst") returns the zone itself as a row (`tz-pst`, always UTC−8), then its top city. |
| `GET /api/cities/lookup/?slugs=london,dubai&tz=Asia/Karachi` | Those cities in order, and the city to start from for a visitor's time zone |
| `GET /api/zones/?tz=Asia/Karachi,Europe/London&from=2026-12-01&to=2027-12-31` | Each zone's offset and clock changes in that range (at most 800 days), from the server's tzdata |

The planner trusts `/api/zones/` over the browser's own rules, and says under the planner
which it used. **Testing a change:** `make test` for the Python side, then `make e2e`, which
also runs the planner's JavaScript against `tests/fixtures/time_cases.json`. After editing
the planner, look at it in light and dark mode and at phone width.

## Sharing, calendar files and the widget

Under the selected slot, the planner offers a meeting title and these actions: Google
Calendar, Outlook (personal), Outlook (work or school), an `.ics` file for Apple Calendar and
other apps, Gmail, any email app, WhatsApp, copy the times, and copy a link to the slot.

| Address | What it is |
| --- | --- |
| `/meeting/?c=karachi,london&d=2026-12-07&t=09:00Z&len=60` | A shared slot: each city's time, and the planner with that slot selected. `noindex`, canonical to `/meeting-planner/` |
| `/ics/?start=2026-12-07T09:00Z&end=2026-12-07T10:00Z&title=Sync&c=karachi,london` | A calendar file for the slot. Nothing is stored |
| `/widget/` | The page where visitors build the clock widget and copy its code |
| `/embed/clock/?c=london,dubai&fmt=24&theme=dark` | The widget itself, the only page other sites may frame. No analytics, no cookies |

The link formats for Google, Outlook, Gmail and WhatsApp are not official APIs and change
now and then. If one stops working, check `static/js/planner/share.js` against the service
(see docs/decisions.md for the formats in use), then run `make e2e`.

## Analytics and the cookie banner

Set `GA4_MEASUREMENT_ID` (from Google Analytics: Admin, Data streams, your web stream) in the
server's `.env`. Without it there is no analytics code and no banner. With it, every visitor
sees a banner with Accept and Reject; nothing is loaded from Google until they accept, and
"Cookie settings" in the footer lets them change their mind. The Privacy page switches to the
version that lists GA4 and its cookies. Events sent: `city_added`, `slot_selected`,
`typed_time_converted`, `calendar_link_clicked`, `ics_downloaded`, `widget_code_copied` and
`share_clicked` (with `method`). To see them, use GA4's Realtime or DebugView report after
accepting the banner yourself.

## Pages and publishing

| Page | Address | Built from |
| --- | --- | --- |
| Home, planner | `/`, `/meeting-planner/` | the planner, plus links to wave-1 pages |
| City | `/time/london/` | the top cities in `data/top_cities.csv` |
| City pair | `/london-to-new-york/` | every ordered pair of the 100 pair cities |
| Zone pair | `/pst-to-ist/` | `data/abbreviation_pairs.csv` |
| Static | `/about/`, `/how-it-works/`, `/contact/`, `/privacy/`, `/terms/`, `/widget/` | templates in `templates/pages/static/` (the widget page: `templates/pages/widget.html`) |

Every page has a row in the `Page` table. A page is public only when it is published;
otherwise it is 404 (staff see a preview), and it is left out of links, sitemaps and
`/llms.txt`.

```sh
docker compose run --rm web python manage.py sync_pages                 # create rows for new data (load_tables runs it)
docker compose run --rm web python manage.py release_wave --dry-run     # list the next wave
docker compose run --rm web python manage.py release_wave               # publish it
docker compose run --rm web python manage.py release_wave --size 100    # a smaller wave
```

The first release publishes wave 1 (`data/wave1.csv`). Each later one publishes the next
`WAVE_SIZE` pages (150) by priority. **Release a new wave only when at least 70% of published
pages show as indexed in Search Console**, about two weeks after the last; log every wave in
[docs/indexing-log.md](docs/indexing-log.md). With `INDEXNOW_KEY` set and a real
`SITE_DOMAIN`, `release_wave` tells IndexNow (Bing and others) about the new pages; generate a
key once with `python -c "import secrets; print(secrets.token_hex(16))"`.

| Address | What it is |
| --- | --- |
| `/sitemap.xml` | Sitemap index: one file per page type (`/sitemaps/cities-1.xml`, ...), 50,000 URLs at most per file, published pages only |
| `/robots.txt` | Generated. AI training crawlers are refused when `ROBOTS_ALLOW_AI_TRAINING=false` |
| `/llms.txt` | A plain summary of the site and its live pages for AI tools |
| `/search/?q=` | City search without JavaScript (noindex); the 404 page uses it |

Pages are cached in Redis until their facts next change (a clock change, local midnight, or
24 hours). Publishing, `load_tables` and a tzdata update clear the cache automatically. To
check an unpublished page, log in to the admin as staff and open its address.

Settings for this part (in `.env`): `SITE_NAME`, `SITE_DOMAIN` (the main address, with `www`:
`www.worldtimetally.com` in production; local development keeps `www.example.com`), `SITE_OWNER` (named on the About page), `CONTACT_EMAIL` (Contact page; empty
shows "coming soon"), `WAVE_SIZE`, `ROBOTS_ALLOW_AI_TRAINING`, `INDEXNOW_KEY`.

## Production

The site runs on one DigitalOcean Droplet as five containers (`docker-compose.prod.yml`):

| Service | What it does |
| --- | --- |
| `caddy` | Ports 80 and 443. HTTPS with the Cloudflare Origin Certificate, the bare domain redirected to `www`, the visitor's IP from Cloudflare, access logs (30 days) |
| `web` | Django under Gunicorn, the image built by GitHub Actions |
| `db` | PostgreSQL 18, data in the `pgdata` volume, not reachable from outside |
| `redis` | The cache (128 MB, nothing saved to disk) |
| `backup` | The nightly database backup to DigitalOcean Spaces (off until a bucket is set) |

Visitors reach it only through Cloudflare: the Droplet's firewall accepts ports 80 and 443
from Cloudflare's addresses only, and SSH (22) from your own IP. Files on the Droplet live in
`/srv/timezone`; log in as `ssh deploy@<droplet-ip>`.

| File | Purpose |
| --- | --- |
| `docker-compose.prod.yml` | The production containers |
| `deploy/Caddyfile`, `deploy/cloudflare-ips.caddy` | Caddy's settings, and the Cloudflare ranges it trusts |
| `deploy/backup/` | The backup image and `backup.sh` |
| `deploy/production.env.example` | Every production setting: fill in and paste into the `PRODUCTION_ENV` secret |
| `.github/workflows/deploy.yml` | Tests, image, deploy |
| `scripts/provision.sh` | Prepares a new Droplet (run once, as root) |
| `scripts/deploy.sh` | Deploy, roll back, status (on the Droplet) |
| `scripts/restore.sh` | Restore a backup, on the Droplet or locally |
| `scripts/manage.sh` | Run a Django command on the Droplet |
| `scripts/crawler-report.sh` | Count search and AI crawler visits from Caddy's logs |
| `scripts/cloudflare_ips.py` | Refresh Cloudflare's address list in Caddy and the firewall |

### First-time setup

Do these once, in order. Values in angle brackets are yours.

**1. Cloudflare (dashboard for worldtimetally.com)**

1. SSL/TLS, Overview: encryption mode **Full (strict)**.
2. SSL/TLS, Edge Certificates: turn on **Always Use HTTPS**. Leave HSTS off there (Django sends
   it).
3. SSL/TLS, Origin Server: **Create Certificate**, RSA, hostnames `worldtimetally.com` and
   `*.worldtimetally.com`, 15 years. Keep the certificate and the private key (the key is
   shown only once): they go into the `ORIGIN_CERT` and `ORIGIN_KEY` secrets.
4. DNS, Records: an **A** record for `worldtimetally.com` and one for `www`, both to the
   Droplet's IP, **Proxied** (orange cloud).
5. Speed and Caching: leave **Rocket Loader** off. Do not add a rule that caches HTML.
6. Security, Bots: check that nothing challenges or blocks verified bots (Googlebot,
   Bingbot). Under AI crawlers, do not set the Training category to Block: it also catches
   Googlebot and Bingbot. AI training crawlers are allowed on this site (Phase 0); if that
   changes, use Cloudflare's "Disallow AI Training" robots option instead, and set
   `ROBOTS_ALLOW_AI_TRAINING=false`.

**2. DigitalOcean**

1. Create a Droplet: Ubuntu 26.04 LTS (or 24.04 LTS), Basic, Regular, **2 GB / 1 CPU**, a
   region near most visitors (London or Frankfurt for Europe, South Asia and the Gulf), your
   SSH key, and tick **Monitoring** (memory and disk graphs and alerts).
2. (Optional, backups are off for now.) A Spaces bucket and an access key limited to
   it, with read, write and delete; see "Back up and restore".
3. Networking, Firewalls: create a firewall for the Droplet with inbound rules
   - SSH, TCP 22: your own IP only;
   - HTTP, TCP 80 and HTTPS, TCP 443: Cloudflare's ranges. Easiest: create the firewall
     with any source for 80 and 443, then run
     `docker compose run --rm --no-deps -e DIGITALOCEAN_TOKEN web python scripts/cloudflare_ips.py --firewall <firewall-id>`
     locally, which replaces those two rules with Cloudflare's current ranges.

   Keep the default outbound rules (all allowed). Note the firewall's ID (in its address).
4. API, Tokens: a token with **firewall read and update** only (custom scopes), for the
   deploy job, which opens SSH to its own runner for the length of a deploy and closes it
   again.
5. Monitoring, Uptime: a check on `https://www.worldtimetally.com/healthz/` with email
   alerts; and Droplet alerts for memory above 90% and disk above 80%.

**3. A deploy key** (on your computer, Git Bash):

```sh
ssh-keygen -t ed25519 -N "" -C github-deploy -f deploy_key
```

`deploy_key.pub` goes to the Droplet (next step); the contents of `deploy_key` become the
`SSH_PRIVATE_KEY` secret. Delete both files afterwards.

**4. Prepare the Droplet** (from the project folder):

```sh
scp scripts/provision.sh root@<droplet-ip>:
ssh root@<droplet-ip> "bash provision.sh '$(cat deploy_key.pub)'"
ssh deploy@<droplet-ip> docker version     # in a new terminal: must work before you go on
ssh-keyscan -t ed25519 <droplet-ip>        # the output is the SSH_KNOWN_HOSTS secret
```

After this, root cannot log in over SSH and passwords are off; use `deploy` (it has sudo).

**5. GitHub** (repository Settings, Secrets and variables, Actions). Secrets:

| Secret | Value |
| --- | --- |
| `PRODUCTION_ENV` | `deploy/production.env.example`, filled in |
| `SSH_PRIVATE_KEY` | the private deploy key |
| `SSH_KNOWN_HOSTS` | the `ssh-keyscan` line |
| `DROPLET_IP` | the Droplet's IP |
| `DIGITALOCEAN_TOKEN` | the firewall token |
| `ORIGIN_CERT`, `ORIGIN_KEY` | the Cloudflare Origin Certificate and its key |

Variables: `FIREWALL_ID` (the firewall's ID), `SITE_DOMAIN` = `www.worldtimetally.com`, and
last, `DEPLOY_ENABLED` = `true`. Until that one is set, pushes to `main` run the tests and
build the image but do not deploy. Optionally add an environment called `production` with
yourself as a required reviewer, so each deploy waits for your click.

**6. First deploy.** Run the Deploy workflow (Actions, Deploy, Run workflow) or push to
`main`. Then, on the Droplet, load the data and create your admin login:

```sh
cd /srv/timezone
scripts/manage.sh import_data            # GeoNames and the data tables, a few minutes
scripts/manage.sh release_wave --dry-run # check the list, then:
scripts/manage.sh release_wave           # publishes wave 1 and pings IndexNow
scripts/manage.sh createsuperuser
scripts/manage.sh add_totp <username>    # scan the QR code with an authenticator app
```

Log the wave in [docs/indexing-log.md](docs/indexing-log.md). The admin is at
`https://www.worldtimetally.com/<DJANGO_ADMIN_URL>`; it asks for the password, then the
6-digit code. A lost phone: `scripts/manage.sh add_totp <username> --replace`.

### Deploy

Merge or push to `main`. `.github/workflows/deploy.yml` then:

1. runs the whole CI (lint, tests, browser tests, production checks);
2. builds the image and pushes it to GitHub Container Registry as
   `ghcr.io/awesomeasfand/timezone:<commit>` (the newest 15 are kept);
3. lets its runner's IP through the firewall to SSH, copies the Compose file, Caddy's
   settings, the scripts, `.env` (from `PRODUCTION_ENV`) and the certificate to
   `/srv/timezone`, and runs `scripts/deploy.sh <commit>` there, which pulls the image,
   **backs up the database** (when backups are on), migrates, restarts, and waits up to 60 seconds for
   `/healthz/` to answer 200. If it does not, the previous image is put back and the job
   fails. The firewall is closed again in every case;
4. checks `https://www.worldtimetally.com/healthz/` through Cloudflare.

Production settings live in the `PRODUCTION_ENV` secret: edit it there and run the Deploy
workflow; changes made to `/srv/timezone/.env` by hand are overwritten by the next deploy.

Migrations are not undone by a rollback, so keep each one safe for the code before it: add
a column or table in one release, start using it, and remove old ones a release later.

After a change to a table in `data/` is deployed, load it: `scripts/manage.sh load_tables`.

### Roll back

On the Droplet:

```sh
cd /srv/timezone
scripts/deploy.sh rollback   # back to the image deployed before the current one
scripts/deploy.sh status     # the live tag, the last deploys, the containers
```

Running `rollback` again goes one more release back. A specific earlier release:
`scripts/deploy.sh <commit>` (images of the last 5 deploys stay on the Droplet; older ones
are pulled from the registry, so log in first, see "Useful commands").

### Back up and restore

**Backups are off for now** (Asfand, 8 December 2026): `BACKUP_S3_BUCKET` is empty, so the
`backup` container only waits, deploys skip their backup, and a restore saves the current
database to `/srv/timezone/restore/` before replacing it. Most data can be rebuilt
(`import_data`, then the same number of `release_wave` runs); what would be lost is the
publishing dates and the admin login. To turn backups on: create a Spaces bucket in the
Droplet's region (private, no CDN) and a Spaces access key limited to it with read, write
and delete, fill in the four `BACKUP_S3_` values in `PRODUCTION_ENV`, and deploy.

When they are on, **backups** run every night at 02:30 UTC: a full `pg_dump` to Spaces, in `database/daily/`
(14 kept) and, on Sundays, `database/weekly/` (8 kept). Every deploy and every restore first
saves one in `database/manual/` (10 kept). If `BACKUP_PING_URL` is set (a free
healthchecks.io check, for example), each good night pings it, and you get an email when a
night is missed. DigitalOcean's own weekly Droplet backups (20% of the Droplet price) are an
optional extra: they save the whole server, not just the database.

```sh
cd /srv/timezone
docker compose -f docker-compose.prod.yml exec backup backup.sh list           # all backups
docker compose -f docker-compose.prod.yml exec backup backup.sh run manual     # one now
```

**Restore on the Droplet** (the site is down for the minute it takes):

```sh
scripts/restore.sh production latest
scripts/restore.sh production daily/timezone-2026-12-08T023000Z.dump
```

It saves the current database first, stops the site, replaces the database, empties the
cache, migrates and starts the site again.

**Restore into the local setup**, to look at production data or to test a backup: download
a `.dump` file from the Spaces bucket in DigitalOcean's dashboard (or copy one from the
Droplet: `scripts/restore.sh` keeps what it fetched in `/srv/timezone/restore/`), then

```sh
scripts/restore.sh local path/to/timezone-....dump
```

This replaces your local database. Run it from Git Bash on Windows.

### Useful commands (on the Droplet, in /srv/timezone)

```sh
docker compose -f docker-compose.prod.yml ps                 # containers and their health
docker compose -f docker-compose.prod.yml logs -f web caddy  # follow the logs
scripts/manage.sh shell                                      # Django shell
scripts/crawler-report.sh                                    # crawler visits, last 7 days
docker compose -f docker-compose.prod.yml exec db psql -U timezone   # database shell
```

To pull an older image by hand, log in to the registry with a GitHub token that can read
packages: `docker login ghcr.io -u <github-user>`.

**Cloudflare's IP ranges** change rarely. Every few months, run locally
`docker compose run --rm --no-deps -e DIGITALOCEAN_TOKEN web python scripts/cloudflare_ips.py --caddy --firewall <firewall-id>`,
then commit `deploy/cloudflare-ips.caddy` if it changed (the next deploy carries it).

**Security in place**: HTTPS only (HSTS one year, preload off), secure cookies, a Content
Security Policy with no inline scripts, `X-Frame-Options: DENY` except the widget, the admin
at a secret address and behind a second factor, the search API rate-limited per visitor IP,
the database and Redis unreachable from outside, SSH keys only, automatic Ubuntu security
updates, Dependabot and `pip-audit` for dependencies.
