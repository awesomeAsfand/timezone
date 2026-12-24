# Time zone site

World clock, time zone converter and meeting planner, built with Django, PostgreSQL, Redis
and Docker. The full brief is in [BRIEF.md](BRIEF.md); choices and their reasons are in
[docs/decisions.md](docs/decisions.md).

Status: **Live at <https://www.worldtimetally.com> since 9 December 2026, wave 1 (147 pages) released.** Next: Phase 7 launch checks (Search Console, Bing, monitoring). Sections marked *(coming)* are filled in by later phases.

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
| `make favicon` | `docker compose --profile e2e run --rm --no-deps e2e python scripts/favicon.py` | Redraw the site icon (`/favicon.ico`, `/favicon.svg`) in `static/root/` from the header logo |

To wipe the local database and start fresh: `docker compose down -v`, then `make up`.

The admin is at <http://localhost:8000/admin/> locally. In production it moves to the
path in `DJANGO_ADMIN_URL`.

## Health check

`/healthz/` returns `200` with `{"status": "ok", ...}` when the database and cache both
answer, and `503` naming the failed part otherwise. Docker, the deploy job and uptime
monitoring all use it.

## Continuous integration

`.github/workflows/ci.yml` runs on every pull request and every push to `main`: lint, migration check, tests against PostgreSQL, Django's production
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
static/root/       files served at the site root: favicon.ico and favicon.svg (make favicon)
scripts/           server scripts (provision, deploy, restore, ...), og_images.py and favicon.py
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
other apps, Gmail, WhatsApp, copy the times, and copy a link to the slot.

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
docker compose run --rm web python manage.py release_wave --size 100    # a smaller wave (only without an approved list)
```

A wave with an approved list publishes that list: `data/wave1.csv`, then `data/wave2.csv` (30
pages), and so on; `--size` is refused for it. A wave without one publishes the next
`WAVE_SIZE` pages (150) by priority. Both pass over any page that would repeat a live page. **Release a new wave only when at least 70% of published
pages show as indexed in Search Console**, about two weeks after the last; log every wave in
[docs/indexing-log.md](docs/indexing-log.md). With `INDEXNOW_KEY` set and a real
`SITE_DOMAIN`, `release_wave` tells IndexNow (Bing and others) about the new pages; generate a
key once with `python -c "import secrets; print(secrets.token_hex(16))"`.

**Held pages.** Pair pages that repeat another published page are held: unpublished and never
picked by a wave. The page with the lower priority number stays. Held pages keep their wave
and publish date; `Page.held_reason` says why.

- **Reverse:** the same two places in the other order (/new-york-to-london/ beside
  /london-to-new-york/). Only one direction of each city pair and zone pair is live; the
  other answers with a 301 (permanent redirect) to it.
- **Same-zone twin:** a city pair whose cities keep the same clocks and weekends as another
  pair's (/london-to-delhi/ beside /london-to-mumbai/, /london-to-toronto/ beside
  /london-to-new-york/), so every figure repeats. It is 404: a redirect would send a Delhi
  visitor to the Mumbai page. `HOLD_SAME_ZONE_TWINS=false` switches this rule off.

City pages link to their live pairs from either side, so /time/tokyo/ links to
/london-to-tokyo/. They also link (at most 6 of each, live pages only) to the cities that keep
the same time (/time/toronto/ to /time/new-york/) and to the zone pairs of the abbreviations
whose main meaning is the city's zone (/time/new-york/ to /est-to-ist/). Staff still preview a
held page at its own address.

```sh
docker compose run --rm web python manage.py hold_pages --dry-run   # list what would be held, and what each repeats
docker compose run --rm web python manage.py hold_pages             # hold them (running it again changes nothing)
```

To bring the production site in line after deploying this (December 2026: 58 of wave 1's
147 pages held, 89 left): run `scripts/manage.sh hold_pages --dry-run` and check it lists 58
pages (27 city pairs "reverse", 16 city pairs "same-zone twin", 15 zone pairs "reverse"),
then `scripts/manage.sh hold_pages`. Check that /sitemaps/city-pairs-1.xml lists 27 URLs and
/sitemaps/zone-pairs-1.xml 15, /new-york-to-london/ answers 301 to /london-to-new-york/,
/london-to-delhi/ and /london-to-toronto/ answer 404, /london-to-mumbai/ answers 200 and
/time/tokyo/ links to /london-to-tokyo/. Log it in docs/indexing-log.md. No need to resubmit
the sitemap: Google reads it again on its own.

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
shows "coming soon"), `WAVE_SIZE`, `HOLD_SAME_ZONE_TWINS`, `ROBOTS_ALLOW_AI_TRAINING`, `INDEXNOW_KEY`.

## Production

The site runs on one DigitalOcean Droplet as five containers (`docker-compose.prod.yml`):

| Service | What it does |
| --- | --- |
| `caddy` | Ports 80 and 443. HTTPS with the Cloudflare Origin Certificate, the bare domain redirected to `www`, the visitor's IP from Cloudflare, access logs (30 days) |
| `web` | Django under Gunicorn, built on the server from the code |
| `db` | PostgreSQL 18, data in the `pgdata` volume, not reachable from outside |
| `redis` | The cache (128 MB, nothing saved to disk) |
| `backup` | The nightly database backup to DigitalOcean Spaces (off until a bucket is set) |

`/srv/timezone` on the Droplet is a clone of this repository. **You deploy from the server**:
push to `main` on GitHub, log in with `ssh deploy@143.198.111.149`, and run
`scripts/deploy.sh`. GitHub only keeps the code and runs the tests (`ci.yml`); it holds no
production secrets. The settings (`.env`) and the Cloudflare certificate (`certs/`) exist
only on the server and are never committed.

Visitors reach the site only through Cloudflare: the Droplet's firewall accepts ports 80 and
443 from Cloudflare's addresses only, and SSH (22) from your own IP.

| File | Purpose |
| --- | --- |
| `docker-compose.prod.yml` | The production containers |
| `deploy/Caddyfile`, `deploy/cloudflare-ips.caddy` | Caddy's settings, and the Cloudflare ranges it trusts |
| `deploy/backup/` | The backup image and `backup.sh` |
| `deploy/production.env.example` | Every production setting, for `/srv/timezone/.env` |
| `scripts/provision.sh` | Prepares a new Droplet (run once, as root) |
| `scripts/deploy.sh` | Deploy, roll back, status (on the server) |
| `scripts/restore.sh` | Restore a backup, on the server or locally |
| `scripts/manage.sh` | Run a Django command on the server |
| `scripts/crawler-report.sh` | Count search and AI crawler visits from Caddy's logs |
| `scripts/cloudflare_ips.py` | Refresh Cloudflare's address list in Caddy and the firewall |

### First-time setup

Done once, in order. Steps 1 to 4 are done for www.worldtimetally.com (December 2026).

**1. Cloudflare** (dashboard for worldtimetally.com)

1. SSL/TLS, Overview: encryption mode **Full (strict)**.
2. SSL/TLS, Edge Certificates: **Always Use HTTPS** on (see step 7). Leave HSTS off there (Django sends it).
3. SSL/TLS, Origin Server: **Create Certificate**, RSA, hostnames `worldtimetally.com` and
   `*.worldtimetally.com`, 15 years. Keep the certificate and the private key (the key is
   shown only once).
4. DNS, Records: an **A** record for `worldtimetally.com` and one for `www`, both to the
   Droplet's IP, **Proxied** (orange cloud).
5. Leave **Rocket Loader** off, add no rule that caches HTML, leave **Bot Fight Mode** off,
   never set the AI crawler "Training" category to Block (it also catches Googlebot and
   Bingbot), and leave Cloudflare's managed robots.txt off (the site makes its own).
6. Scrape Shield, **Email Address Obfuscation**: it rewrites email links in the HTML into
   links to `/cdn-cgi/l/email-protection`, which Googlebot crawls and gets 404. No page has an
   email link today (the planner's Email button was removed in December 2026). If you set
   `CONTACT_EMAIL`, the Contact and About pages get one: turn this setting off then.
7. Rules, **Redirect Rules**: send the bare domain to `www` in one step. Without this,
   http://worldtimetally.com/ takes two redirects (Cloudflare's Always Use HTTPS first, then
   Caddy). Create rule: name `Bare domain to www`; custom filter expression
   `(http.host eq "worldtimetally.com")`; then type **Dynamic**, expression
   `concat("https://www.worldtimetally.com", http.request.uri.path)`, status **301**,
   **Preserve query string** ticked; Deploy. Test with
   `curl -sI http://worldtimetally.com/time/london/` (in PowerShell, `curl.exe`): one 301 whose
   `Location` starts with `https://www.`.
   If it still takes two hops, turn **Always Use HTTPS** off (SSL/TLS, Edge Certificates) and
   add a second rule straight away, so plain http is still upgraded: name `www http to https`,
   expression `(http.host eq "www.worldtimetally.com" and not ssl)`, the same dynamic target,
   301 and query string. Then each of http and https, with and without `www`, should take at
   most one 301 to `https://www.worldtimetally.com/`.

**2. DigitalOcean Droplet**: Ubuntu LTS, 2 GB / 1 CPU, your SSH key, Monitoring ticked.

**3. Firewall** (Networking, Firewalls): SSH (22) from your IP only; HTTP and HTTPS from
Cloudflare's ranges, set with a token that has firewall read and update:

```sh
docker compose run --rm --no-deps -e DIGITALOCEAN_TOKEN web python scripts/cloudflare_ips.py --firewall <firewall-id>
```

If your home IP changes, edit the SSH rule's source in the dashboard. If you are locked out,
the Droplet's Recovery Console still works.

**4. Prepare the Droplet** (Git Bash, from this folder):

```sh
scp scripts/provision.sh root@<droplet-ip>:
ssh root@<droplet-ip> bash provision.sh
```

It installs Docker, turns on automatic security updates, adds swap, creates the `deploy`
user (your SSH keys) and `/srv/timezone`, and turns off root and password logins.

**5. Let the server read the code from GitHub.** On the server (`ssh deploy@<droplet-ip>`):

```sh
[ -f ~/.ssh/id_ed25519 ] || ssh-keygen -t ed25519 -N "" -C worldtimetally-server -f ~/.ssh/id_ed25519
ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts
cat ~/.ssh/id_ed25519.pub
```

On GitHub: the repository's **Settings**, **Deploy keys**, **Add deploy key**: title
`worldtimetally-server`, paste the line, leave **Allow write access** off. Then, on the server:

```sh
cd /srv/timezone
git init -b main
git remote add origin git@github.com:awesomeAsfand/timezone.git
git pull origin main
```

**6. Settings and certificate on the server** (your computer, Git Bash):

```sh
scp ~/worldtimetally-keys/production.env deploy@<droplet-ip>:/srv/timezone/.env
```

`production.env` is `deploy/production.env.example` filled in, with random values from
`openssl rand -hex 32`. Then, on the server, put the Cloudflare Origin Certificate and its
key in place (paste each, then press Ctrl+D on an empty line):

```sh
cd /srv/timezone
cat > certs/origin.pem   # paste the certificate, -----BEGIN... to -----END...-----
cat > certs/origin.key   # paste the private key
chmod 600 .env certs/*
```

**7. First deploy**, on the server:

```sh
cd /srv/timezone
scripts/deploy.sh
```

The first build takes a few minutes. Then load the data and create your admin login:

```sh
scripts/manage.sh import_data            # GeoNames and the data tables, a few minutes
scripts/manage.sh release_wave --dry-run # check the list, then:
scripts/manage.sh release_wave           # publishes wave 1 and pings IndexNow
scripts/manage.sh createsuperuser
scripts/manage.sh add_totp <username>    # scan the QR code with an authenticator app
```

Log the wave in [docs/indexing-log.md](docs/indexing-log.md). The admin is at
`https://www.worldtimetally.com/<DJANGO_ADMIN_URL>`; it asks for the password, then the
6-digit code. A lost phone: `scripts/manage.sh add_totp <username> --replace`.

**8. Monitoring** (DigitalOcean): an Uptime check on
`https://www.worldtimetally.com/healthz/` with email alerts, and Droplet alerts for memory
above 90% and disk above 80%.

### Deploy

1. Merge or push your change to `main` on GitHub. The tests run there (Actions, CI); wait
   for them to pass.
2. On the server:

```sh
ssh deploy@143.198.111.149
cd /srv/timezone
scripts/deploy.sh
```

`deploy.sh` pulls `main`, builds the image on the server (tagged with the commit), backs up
the database when backups are on, migrates, restarts, and waits up to 60 seconds for
`/healthz/` to answer 200. If it does not, the previous release is put back and the script
says so.

**Changing a setting**: edit `/srv/timezone/.env` on the server, then run
`scripts/deploy.sh` (it restarts the site with the new value). Keep a copy of `.env` in your
password manager. Never change `POSTGRES_PASSWORD`: the database was created with it.

Migrations are not undone by a rollback, so keep each one safe for the code before it: add
a column or table in one release, start using it, and remove old ones a release later.

After a change to a table in `data/` is deployed, load it: `scripts/manage.sh load_tables`.

### Roll back

On the server:

```sh
scripts/deploy.sh rollback   # back to the release deployed before the current one
scripts/deploy.sh status     # the live release, the last deploys, the containers
```

Running `rollback` again goes one more release back (images of the last 5 deploys are kept
on the server). The next `scripts/deploy.sh` deploys the latest `main` again, so fix or
revert the bad change on GitHub first.

### Back up and restore

**Backups are off for now** (Asfand, 8 December 2026): `BACKUP_S3_BUCKET` is empty, so the
`backup` container only waits, deploys skip their backup, and a restore saves the current
database to `/srv/timezone/restore/` before replacing it. Most data can be rebuilt
(`import_data`, then the same number of `release_wave` runs); what would be lost is the
publishing dates and the admin login. To turn backups on: create a Spaces bucket in the
Droplet's region (private, no CDN) and a Spaces access key limited to it with read, write
and delete, fill in the four `BACKUP_S3_` values in `.env`, and run `scripts/deploy.sh`.

When they are on, **backups** run every night at 02:30 UTC: a full `pg_dump` to Spaces, in
`database/daily/` (14 kept) and, on Sundays, `database/weekly/` (8 kept). Every deploy and
every restore first saves one in `database/manual/` (10 kept). If `BACKUP_PING_URL` is set
(a free healthchecks.io check, for example), each good night pings it, and you get an email
when a night is missed.

```sh
docker compose -f docker-compose.prod.yml exec backup backup.sh list           # all backups
docker compose -f docker-compose.prod.yml exec backup backup.sh run manual     # one now
```

**Restore on the server** (the site is down for the minute it takes):

```sh
scripts/restore.sh production restore/<file>.dump    # a file on the server
scripts/restore.sh production latest                 # the newest in Spaces, when on
```

It saves the current database first, stops the site, replaces the database, empties the
cache, migrates and starts the site again.

**Restore into the local setup**, to look at production data: copy a dump from the server
(`scp deploy@<droplet-ip>:/srv/timezone/restore/<file>.dump .`) or from Spaces, then
`scripts/restore.sh local <file>.dump` in Git Bash. This replaces your local database.

### Useful commands (on the server, in /srv/timezone)

```sh
docker compose -f docker-compose.prod.yml ps                 # containers and their health
docker compose -f docker-compose.prod.yml logs -f web caddy  # follow the logs
scripts/manage.sh shell                                      # Django shell
scripts/crawler-report.sh                                    # crawler visits, last 7 days
docker compose -f docker-compose.prod.yml exec db psql -U timezone   # database shell
```

**Cloudflare's IP ranges** change rarely. Every few months, run locally
`docker compose run --rm --no-deps -e DIGITALOCEAN_TOKEN web python scripts/cloudflare_ips.py --caddy --firewall <firewall-id>`,
then commit `deploy/cloudflare-ips.caddy` if it changed and deploy.

**Security in place**: HTTPS only (HSTS one year, preload off), secure cookies, a Content
Security Policy with no inline scripts, `X-Frame-Options: DENY` except the widget, the admin
at a secret address and behind a second factor, the search API rate-limited per visitor IP,
the database and Redis unreachable from outside, SSH keys only and only from your IP,
automatic Ubuntu security updates, Dependabot and `pip-audit` for dependencies.
