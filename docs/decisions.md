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
| Playwright | 1.65.3 | Browser tests; supports the image's Debian 13 |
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
- **astral**: sunrise and sunset on city pages, from each city's coordinates (the brief
  names it; small, pure Python, no further dependencies).

### Development and CI (`requirements/dev.txt`)

- **pytest, pytest-django**: the test runner the brief fixes.
- **ruff**: linting and formatting.
- **pip-audit**: checks the runtime packages for known vulnerabilities.

### Browser tests (`requirements/e2e.txt`, only in the `e2e` Docker stage)

- **playwright**: drives a headless Chromium for the browser tests the brief asks for, and
  runs the planner's JavaScript against the shared time fixture, so no Node.js is needed.
- **pytest-playwright**: gives pytest the `page` and `browser` fixtures.
- **axe-playwright-python**: runs the axe accessibility checker in those pages.

### Not Python packages

- **Tailwind CSS standalone CLI**: builds the CSS without Node.js (frontend option 1).
- **Playwright's headless Chromium** (`playwright install --only-shell chromium`), in the
  `e2e` image only. Never in the production image.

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

## Implementation choices (Phase 3: the planner)

- **Plain ES modules, no build step.** `static/js/planner/`: `time.js` (time maths),
  `plan.js` (the day model and best-time finder), `parse.js` (typed times), `api.js`,
  `store.js` (address and local storage) and `main.js` (drawing and events). Production
  storage (`config/storage.py`) rewrites their imports to the hashed file names, so a deploy
  never mixes a new `main.js` with an old cached `time.js`.
- **The server's time zone rules win.** `/api/zones/?tz=…&from=…&to=…` returns each zone's
  offset and clock changes for the dates on screen and the next year (for "Clock changes
  ahead"); the planner draws every figure from it, and uses the browser's `Intl` rules only
  for a zone and date the response does not cover, or when the request fails. A note under
  the planner says which source is in use. Clock changes are computed per zone and year
  and cached without expiry, keyed by the tzdata version.
- **zoneinfo now reads the pinned tzdata package.** It had been reading Debian's zone files
  first (also 2026f today, but they would drift). `PYTHONTZPATH` is set empty in the
  Dockerfile and in CI; a test checks it.
- **The same fixture, twice in the browser.** `tests/fixtures/time_cases.json` runs in
  Chromium with the server's data and again with the browser's rules only. Both pass.
- **Cities in the address by slug**: `/meeting-planner/#karachi,london,new-york` (at most
  12). The prototype's three-letter codes are replaced by slugs, which every city has;
  short codes for slot links remain a Phase 5 item.
- **A visitor's first list** starts with the top city in their own time zone (`tz_city` from
  `/api/cities/lookup/`; an old zone name such as `Asia/Calcutta` falls back to a top city
  with the same offsets), then London, New York, Dubai, Singapore, Tokyo and Sydney, skipping
  repeats of a time zone, up to five rows. This default is a UI choice, easy to change in
  `pages/planner.py`.
- **Weekend days come from the approved table** with every city the API returns, so the
  planner no longer has its own list. A city's own change (settings dialog) is kept in
  local storage. The dialog names the country's usual weekend.
- **Search finds short names and zones.** "NYC", "LA" and "KL" match whole alternate names
  (queries of up to three letters only; longer ones would let Qarshi's "Karchi" outrank
  Karachi). "PST", "GMT" or "IST" add the zone's top city, labelled with the meaning used
  ("PST (UTC−8) – Pacific"); AST offers both meanings. "UTC" adds a UTC row.
- **Typed times add the city** when it is not on the list yet ("noon Tokyo" adds Tokyo),
  so the selected slot is visible in its row.
- **The grid is an ARIA grid** with one tab stop: arrow keys move, Shift with left or right
  lengthens the slot, Home and End jump, Enter on a name opens its settings. Each cell has
  screen-reader text (date, time, weekend, night or working hours). Hour columns are at
  least 44 px wide, as are all other controls. axe passes in light and dark mode.
- **System fonts instead of Inter.** The prototype loads Inter from Google Fonts; a
  third-party font request costs speed and sends visitor IPs to Google. The planner uses
  the system font stack. Inter could be self-hosted later (about 100 KB) if Asfand wants it.
- **The planner's styles live in `assets/css/site.css`**, scoped under `.pl`, with the
  prototype's colours as CSS variables and `light-dark()` for dark mode. Tailwind's watcher
  does not rebuild when an `@import`-ed file changes, so it is one file.
- **Copy times, Google Calendar and Outlook links are the prototype's.** The full share
  and schedule panel replaces them in Phase 5. Analytics calls (`city_added`,
  `slot_selected`, `typed_time_converted`) go through a stub that does nothing until GA4 and
  consent arrive in Phase 5.
- **Browser tests run against one live server per session** on the test database with the
  150-city sample (pytest-django's own `live_server` empties the database after each test).
  The search rate limit is raised for the `e2e` service only.

## Implementation choices (Phase 4: pages and SEO)

- **One `Page` row per page** (`pages/models.py`): kind (static, city, city pair, zone pair),
  path, `published`, `wave`, `published_at` and a priority. `sync_pages` (run by
  `load_tables`) creates a row for every page the data allows and never unpublishes one.
  Everything public goes through `Page.objects.live()`: views, links, sitemaps and
  `llms.txt`, so an unpublished page is 404 and linked from nowhere. Staff see an
  unpublished page with a "Preview" banner and `noindex`.
- **Wave 1 is `data/wave1.csv` (148 pages).** Later waves take the next unpublished pages by
  priority: 7 city pairs, 4 cities and 3 zone pairs at a time, each list in rank order, as in
  wave 1. Default size `WAVE_SIZE=150`. `release_wave` pings IndexNow only when
  `INDEXNOW_KEY` is set and `SITE_DOMAIN` is not `example.com`; the key file is served at
  `/<key>.txt`. Google is not pinged (it retired its sitemap ping); the sitemap carries the
  change.
- **`/widget/` has a Page row and is in wave 1, but stays 404** until Phase 5 builds it:
  a static page is live only when it is also in `pages/registry.py`.
- **Caching.** Whole pages are cached in Redis until the first of: the next clock change in
  any zone the page shows, local midnight in the page's "today" zone (sunrise, the
  conversion table's date), or 24 hours. The key includes a pages version (bumped by any
  `Page` change and by `load_tables`), the search version and the tzdata version, so a
  release, a data load or a tzdata update shows at once. Cached HTML holds no current time:
  live clocks (`static/js/clock.js`) are drawn from the offset and next change written in the
  page. A test renders pages seven minutes apart and compares the HTML.
- **"Updated" and `dateModified`** are the latest of: the data date (`facts.DATA_UPDATED`,
  4 December 2026, the data review), the last clock change in a zone the page shows, and the
  day the page was published. Sitemap `lastmod` uses the same date.
- **Business hubs** for the overlap tables on city pages: New York, London, Dubai, Singapore,
  Tokyo and Sydney (a city is not compared with itself; five are shown). Working hours are
  9:00 to 17:00 on both sides, the planner's default.
- **Titles carry the page's numbers**: "Time in Karachi, Pakistan: PKT (UTC+5), no daylight
  saving", "London to New York City time: New York City is 5 hours behind", "PST to IST:
  9:00 am PST is 10:30 pm IST". Each page answers in one sentence under the H1 and ends with
  4 to 6 questions, repeated as FAQPage data. Zone pairs whose abbreviation has two equally
  common meanings (AST) convert both and say so; others name the meaning used and list the
  rest.
- **robots.txt is generated** (`pages/views.py`). Search and answer crawlers (Googlebot,
  Bingbot, OAI-SearchBot, ChatGPT-User, Claude-SearchBot, Claude-User, PerplexityBot,
  Perplexity-User) are always allowed; training crawlers (GPTBot, ClaudeBot,
  Google-Extended, CCBot) are allowed while `ROBOTS_ALLOW_AI_TRAINING=true` (Asfand's Phase 0
  answer) and get `Disallow: /` when it is false. `/api/` and `/ics/` are disallowed for all.
  Names checked against each vendor's crawler page on 5 December 2026.
- **`/llms.txt`** (Asfand asked for it): a Markdown summary of the site, how to read its
  pages, and every live page by type. Generated from the same `live()` list.
- **Site name and domain are settings** (`SITE_NAME`, `SITE_DOMAIN`, placeholder
  `example.com`) until Asfand chooses a brand. Preview images (`static/og/`, one per page
  type, drawn by `make og-images`) carry no name, so they will not need redrawing.
- **The privacy page describes the site as it is now**: local storage only, no cookies, no
  analytics. Phase 5 adds GA4 and the consent banner and updates the page first.
- **The pair pages embed the planner** with their two cities. It does not save its list or
  change the address, so a visitor's own list on `/meeting-planner/` is kept; a link opens
  the pair in the full planner.
- **Search without JavaScript**: `/search/?q=` (noindex) links each match's city page if it
  is live, otherwise the planner with that city. The 404 page offers the same search.
