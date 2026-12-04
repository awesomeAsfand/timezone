# Time Zone Site: Build Prompt for Claude Code

Dec 4, 2026 · @asfand

## How to use this prompt

Export this doc as Markdown, save it as `BRIEF.md` in an empty project folder, and tell Claude Code: "Read BRIEF.md and follow it, starting with Phase 0." Everything from the next section down is written to the coding agent.

- Put the Overlap prototype file (`index.html`, the single-page planner built earlier) in the same folder at `reference/overlap-prototype.html`. The agent ports its logic.
- Decisions already made: global audience, focused launch scope with only 100–200 pages open to Google at first, PostgreSQL, Docker locally and in production, one DigitalOcean Droplet (a rented virtual server), GitHub Actions deploys, Google Analytics 4, SEO and AEO built in, no sign-in, no ads at launch, a domain bought and managed on Cloudflare, placeholder `example.com`.
- The agent will stop and ask you at the points listed under Phases. The frontend choice is the first of them.

## Your role and working rules

You are the sole engineer building a production time zone website with Django, PostgreSQL and Docker, deployed to one DigitalOcean Droplet. The owner, Asfand, is a solo developer who knows Django. He wants a simple, maintainable codebase over a clever one.

1. Work in the phases listed below. Commit at the end of each phase with a clear message, and stop where a phase says STOP.
2. Before relying on any version, file, licence or price in this brief, check the current one (Django LTS, PostgreSQL, Tailwind, GeoNames files and licence, DigitalOcean Droplet sizes). Report anything that differs from this brief.
3. Never invent data. Weekend days, time zone abbreviations and city rankings come from named sources or from tables Asfand approves. Mark anything uncertain for his review.
4. Keep dependencies few. Every package you add needs a one-line reason in `docs/decisions.md`.
5. Write tests as you go (see Testing). A phase is not done until its tests pass in Docker.
6. Keep secrets out of the repository. Use a `.env` file locally, GitHub Secrets for deploys, and commit only `.env.example`.
7. Write a `README.md` runbook: how to start locally, import data, run tests, deploy, back up and restore.
8. When something in this brief is unclear or seems wrong, ask instead of guessing.

## The product

We are building a world clock, time zone converter and meeting planner for a global audience, in the same category as worldtimebuddy.com, timeanddate.com and savvytime.com. Traffic will come mainly from Google, through thousands of server-rendered pages generated from a city database (programmatic SEO). Do not copy any competitor's name, text, layout or design.

The core is the planner from the prototype: one row per city, 24 hour cells aligned to a home city, coloured night, twilight, daytime and working hours. We aim to beat competitors on four things they do poorly:

- **Best-time finder:** a strip above the grid counts how many cities are in working hours each hour, and a panel lists the best windows, who misses out, and a better day in the coming week if one exists.
- **Country weekends:** Friday–Saturday weekends in Saudi Arabia, Qatar, Kuwait and others are handled correctly, as are custom weekends per city.
- **Clock-change warnings:** the next daylight saving switch for each city, and how a recurring meeting set in one city's time moves for the others.
- **Typed input:** "3pm Dubai tomorrow" or "9:30 London Monday" selects that slot.

Each city also has editable working hours (default 9:00–17:00) and weekend days. The city list lives in the page address and the browser's local storage. There are no user accounts at launch.

## Launch scope

Launch builds about 10,500 pages, but only the 100–200 most important are open to Google at first; the rest are released in waves (see Staged release to Google). The planner can search every city in the database. The prototype is a starting point; this table lists what it lacks and what launch needs.

| Area | Prototype today | Needed at launch |
| --- | --- | --- |
| Cities | 114 typed into the page | GeoNames import (tens of thousands), searchable through an API |
| Pages | One page | Home, \~300 city pages, \~9,900 city-pair pages, \~200 zone-abbreviation pairs, static pages; only 100–200 published to Google at launch |
| Rendering | JavaScript only | Server-rendered facts on every indexable page, JavaScript for live time and the planner |
| Weekend rules | 16 countries, unverified | A sourced, reviewed table for every country in the database |
| Abbreviations | A few aliases | A curated table with ambiguity handled (IST, CST, BST) |
| Calendar export | Google and Outlook links | A share and schedule panel: Google Calendar, Outlook (personal and work), .ics file, Gmail, any email app, WhatsApp, copy as text, link to the exact slot |
| Widget | None | Embeddable clock widget and an embed-code page |
| Analytics | None | Google Analytics 4 with a consent banner |
| Time data updates | Browser only | Server time zone data kept current, plus tests that server and browser agree |

Out of scope at launch, but do not block them later:

- Sign-in and saved lists across devices. Use a custom Django user model from the first migration so accounts can be added without a painful migration.
- Ads. Keep the templates able to take ad slots later.
- Public holidays, translations, a mobile app and a browser extension.

## Page types, URLs, SEO and AEO

Every indexable page must carry facts computed for that page, because Google's spam policies target large sets of near-identical template pages ("scaled content abuse"). If a page has too few unique facts, mark it `noindex` rather than padding it with filler text.

| Page | URL pattern | Pages built | Unique content it must show |
| --- | --- | --- | --- |
| Home | `/` | 1 | The planner, preloaded from the visitor's own time zone |
| City | `/time/<city-slug>/` | \~300 top cities | UTC offset now and after the next clock change, DST dates for the next 12 months, sunrise and sunset today, weekend days, business-hours overlap with 5 major hubs, links to its top pairs |
| City pair | `/<city-a>-to-<city-b>/` | \~9,900 (pairs among the top 100, both directions) | Gap now and after each side's next clock change, a 24-row conversion table written in A's time, the working-hours overlap window, weekend differences, the planner preloaded with both |
| Zone pair | `/<abbr-a>-to-<abbr-b>/` (for example `/pst-to-ist/`) | \~200 approved pairs | Which zones the abbreviations mean, whether they are in use today, the conversion table, links to representative city pairs |
| Planner | `/meeting-planner/` | 1 | The full planner |
| Widget | `/widget/` | 1 | Embed-code generator |
| Static | `/about/`, `/privacy/`, `/terms/`, `/contact/` | 4 | GeoNames attribution on About and in the footer |

Rules for every page:

- **Server-rendered facts.** All text above is in the HTML Django returns. JavaScript only adds live clocks and the interactive planner.
- **Caching versus live time.** Cache full pages (Redis, an in-memory store), but never bake the current time into cached HTML. Server text uses offsets and dates, which change only at clock changes. Expire a page's cache at the next clock change of any city it shows, or daily, whichever comes first.
- **Slugs.** Lowercase ASCII, accents removed (São Paulo → `sao-paulo`). When two cities share a name, add the region or country (`portland-oregon`, `portland-maine`). Never change a published slug without a 301 redirect.
- **Both directions of a pair** are separate pages with direction-specific tables and self-referencing canonical tags.
- **Titles and descriptions** come from templates with the page's own numbers in them, for example "Karachi to London time: 4 hours behind now".
- **Structured data:** BreadcrumbList on every page, WebPage with dateModified, Organization on the home page, and FAQPage only where the same questions and answers are visible on the page. Do not expect FAQ rich results in Google.
- **Sitemaps:** a sitemap index split by page type, listing published pages only, at most 50,000 URLs per file, with `lastmod` set to the last data change, not the request time.
- **robots.txt and noindex:** the search API, the /embed/ pages and the .ics endpoint are never indexed; unpublished pages follow Staged release to Google below.
- **Internal links:** city pages link to their top pairs; pair pages link to the reverse pair and to 6 related pairs, counting only published pages. The home page links to every wave-1 page.
- **Speed:** each indexable page scores at least 90 for mobile performance in Lighthouse (Google's page-quality audit tool), with no JavaScript framework required to read it.
- **Unlisted cities:** every imported city works in the planner and search, but has no page until a wave publishes it.

### Staged release to Google

Google sees 100–200 pages at launch, not 10,500. A new domain gets crawled slowly, and pages get indexed faster when every page Google finds is strong and well linked.

- Every generated page has a `published` flag and a `wave` number in the database, editable in the Django admin. The first wave's size is a setting, default 150.
- Unpublished pages return 404 (not found), appear in no sitemap, and are never linked from a published page. The planner still works for every city.
- Wave 1, which you propose and Asfand approves: home, planner, widget page and static pages; about 40 city pages; about 70 city pairs; about 30 zone-abbreviation pairs. Rank by search demand (Asfand can supply keyword volumes) and by the busiest corridors (US, UK, Europe, Gulf, South Asia).
- Release the next wave of 100–200 pages only when at least 70% of published pages show as indexed in Google Search Console's Pages report, checked about two weeks after the last release. A `release_wave` management command publishes the next wave and updates the sitemap's `lastmod` dates.
- Keep `docs/indexing-log.md` as a table: wave, release date, pages published, pages indexed after 2 and 4 weeks.

A draft wave-1 list of 148 pages, scored with worldwide Google Keyword Planner volume ranges, is in Wave 1 candidates. Use it as the starting point for your proposal, weigh each page by its volume, and keep Asfand's edits.

### Technical SEO checklist

These apply to every page type from Phase 4 onward.

- One canonical address: HTTPS only, `www` or the bare domain chosen once, consistent trailing slashes, every other variant 301-redirected.
- A unique title and meta description on every page, one H1, and H2s that describe their section.
- Open Graph and Twitter card tags (the preview shown when a link is shared), with one generated preview image per page type.
- A useful custom 404 page with city search, and a plain 500 page.
- Semantic HTML: conversion tables as real `<table>` elements with header cells, `lang="en"`, no text inside images.
- Core Web Vitals (Google's loading, responsiveness and layout-stability measures) in the green on mobile.
- The domain verified in Google Search Console and Bing Webmaster Tools, with the sitemap index submitted to both.
- IndexNow (a protocol that tells Bing and other engines about new or changed URLs at once) pinged by `release_wave` for each new wave.

### AEO: getting cited by AI answer engines

AI assistants such as ChatGPT search, Perplexity, Claude and Google's AI Overviews quote pages that state the answer plainly, load without JavaScript and let their crawlers in. Build every indexable page for that.

- **Answer first.** Right under the H1, one sentence answers the page's main question with numbers, for example "Karachi is 5 hours ahead of London now; from 28 March 2027 the gap is 4 hours."
- **A short Q&A block.** 4–6 questions people actually ask (current time, the gap, daylight saving status, best meeting time, weekend difference), each answered in one or two sentences with figures. Write questions as natural sentences, as H3s.
- **Facts in text.** Every figure appears in HTML text, not only in the planner or an image. Name zones both ways ("PKT, Pakistan Standard Time") and keep numbers identical everywhere on the page.
- **Freshness.** A visible "Updated" date and `dateModified` that change only when the page's facts change, for example after a clock change or a data update.
- **Crawler access.** Generate `robots.txt` from a setting. Allow search and answer crawlers: Googlebot, Bingbot, OAI-SearchBot (ChatGPT search), ChatGPT-User, Claude-SearchBot, Claude-User, PerplexityBot and Perplexity-User. Allowing or refusing AI training crawlers (GPTBot, ClaudeBot, Google-Extended, CCBot) is Asfand's choice; ask in Phase 0. Check each vendor's current crawler documentation, for example [OpenAI's](https://developers.openai.com/api/docs/bots).
- **Cloudflare trap.** Cloudflare sorts AI crawlers into Search, Agent and Training. Blocking Training also blocks mixed-purpose crawlers such as Googlebot and Bingbot, so never set Training to Block. To refuse training while staying in search, use Cloudflare's "Disallow AI Training" option. New Cloudflare domains block Training and Agent by default on pages that show ads, so review this again when ads are added. Confirm with test requests that every allowed crawler gets a 200 response. [Source](https://blog.cloudflare.com/accountable-mixed-use-ai-crawlers/)
- **Measure it.** Track GA4 referrals from chatgpt.com, perplexity.ai, claude.ai, gemini.google.com and copilot.microsoft.com, and count allowed AI crawler requests weekly from Caddy's logs. Add both to `docs/indexing-log.md`.
- **Optional:** a `/llms.txt` file (a proposed plain-text site summary for AI tools). It costs little but its benefit is unproven; add it only if Asfand wants it.

**Trust pages.** Add `/how-it-works/`: where the data comes from (GeoNames, the IANA time zone database and its version, the weekend table), how often each is updated, and a dated log of data changes. Make the About page name the person behind the site and explain how to report a wrong time. Both support Google's E-E-A-T judgement (whether a site shows experience, expertise, authority and trust) and give AI tools a reason to cite the site. Both are in wave 1.

## Data to fetch and build

Five datasets drive the site; two are downloaded and three are built and then approved by Asfand. Write each importer as a Django management command that can be re-run safely (it updates existing rows instead of duplicating them) and caches downloads in a Docker volume.

| Dataset | Source | What to do | Review by Asfand |
| --- | --- | --- | --- |
| Cities | GeoNames (geonames.org) free downloads: `cities15000.zip` (cities over 15,000 people), `countryInfo.txt`, `admin1CodesASCII.txt` (region names) | Import name, ASCII name, country, region, latitude, longitude, population and IANA time zone. Optionally load alternate names for search (`alternateNamesV2.zip`, large, import only the languages and names needed). Check the current licence (it has been CC BY 4.0) and add the attribution it requires. | No |
| Time zone rules | Python's `zoneinfo` with the `tzdata` package pinned in requirements | Use for every server calculation. Have Dependabot (GitHub's automatic dependency updates) propose `tzdata` updates; each update triggers a rebuild and deploy. | No |
| Weekend days by country | No single authoritative dataset exists | Build `data/weekends.csv` (country code, weekend days, source URL, date checked). Default Saturday–Sunday. Flag countries with recent changes or mixed practice, such as Iran, Afghanistan, Nepal, Brunei, and Malaysian states that differ. | Yes, before Phase 3 |
| Zone abbreviations | Curated by you | Build `data/abbreviations.csv` mapping each abbreviation to its zone(s) and standard or daylight status. Ambiguous ones (IST = India, Irish or Israel; CST = US Central or China; BST = British Summer or Bangladesh) get a disambiguation block on their pages. | Yes, with the list of \~200 pairs |
| Top cities | Built from GeoNames population plus a hand list of business hubs | Produce `data/top_cities.csv`: the \~300 cities that get pages, and the top 100 used for pairs. Population alone over-ranks some cities and misses hubs such as San Francisco, Zurich and Dubai, so adjust and explain. | Yes |

Also compute, without fetching anything:

- Sunrise and sunset per city with a small, maintained library (for example `astral`), using the city's coordinates.
- The next 12 months of clock changes per time zone, from `zoneinfo`.

The browser keeps its own copy of the time zone database, which can lag the server's. Add a test fixture of known instants (see Testing) that the Python and JavaScript code must both pass, so the two never disagree on the dates that matter.

**Accuracy safeguard.** Do not trust the visitor's browser alone: old phones carry outdated time zone rules, and countries change rules at short notice (Kazakhstan moved to a single time zone in 2024). A cached endpoint, `/api/zones/`, returns each visible zone's offsets and clock-change instants for the dates on screen, computed with `zoneinfo`. The planner uses it and falls back to the browser's `Intl` API only if the request fails. Subscribe the project's email address to IANA's tz-announce mailing list (where time zone rule changes are announced), review the weekend table every quarter, and log each data check in `docs/data-log.md`.

## Tech stack and the frontend decision

The backend is fixed; the frontend is Asfand's choice, which you must ask for before writing any UI.

| Part | Choice |
| --- | --- |
| Language and framework | Python 3.12 or newer, the current Django LTS release (5.2 at the time of writing; confirm) |
| Database | PostgreSQL 17 or newer, with the `pg_trgm` and `unaccent` extensions for fuzzy, accent-insensitive city search |
| Cache | Redis |
| App server | Gunicorn (runs Django in production) |
| Web server and HTTPS | Caddy (reverse proxy) behind Cloudflare's proxy, using a Cloudflare Origin Certificate |
| Static files | WhiteNoise (serves CSS and JS from Django with long cache headers) |
| Time maths | `zoneinfo` on the server, the browser's `Intl` API on the client |
| Tests | pytest with pytest-django; Playwright for a few browser tests |

**Frontend: STOP and ask.** Present these three options to Asfand with a short trade-off for each, then wait for his choice. He leans towards the first.

1. **Django templates + Tailwind CSS + plain JavaScript modules.** Tailwind's standalone command-line tool builds the CSS without Node.js. The planner is one small JavaScript module ported from the prototype. Fewest moving parts.
2. **Option 1 plus Alpine.js and htmx.** Alpine.js (a \~15 KB library) adds small interactive behaviour in HTML attributes; htmx swaps in HTML fragments from the server, for example search results. Less hand-written JavaScript, two more libraries to learn.
3. **Option 1 with the planner built by Vite in TypeScript.** Vite (a build tool) bundles a typed planner; pages stay server-rendered. Safer refactoring of the planner, but it adds Node.js to the build.

Whatever is chosen: no single-page-app framework (React, Vue), all text readable without JavaScript, the planner's colours and states taken from the prototype unless Asfand asks for a new look, a dark mode that follows the visitor's system setting, and touch-friendly controls of at least 44 px. The site meets WCAG 2.2 AA (the standard accessibility guidelines): the hour grid works by keyboard, every control and cell has a screen-reader label, and colours pass contrast checks in light and dark mode.

## Local development with Docker

Local development runs entirely in Docker Compose (a tool that starts several containers from one file), using the same Dockerfile as production so the two cannot drift apart.

- **One multi-stage Dockerfile:** a build stage (Python dependencies, plus the Tailwind CSS build if option 1 or 2 is chosen) and a slim runtime stage that runs as a non-root user.
- **`docker-compose.yml` for local work:** `web` (Django's development server with code mounted for live reload), `db` (PostgreSQL with a named volume), `redis`, and a CSS watcher if the frontend needs one. Add health checks so `web` waits for `db`.
- **`.env.example`** listing every setting with safe local defaults: secret key, database URL, Redis URL, allowed hosts, site domain (`example.com`), GA4 measurement ID (empty locally), and the backup storage keys (empty locally).
- **Settings split** into base, local and production modules, all configured from environment variables.
- **A `Makefile`** with short commands: `make up`, `make down`, `make migrate`, `make import-data` (downloads and imports GeoNames, then loads the three CSV tables), `make test`, `make e2e` (browser tests), `make shell`, `make lint`.
- **A small sample dataset** (about 150 cities) for fast tests and first runs, so a fresh clone works in minutes before the full import.
- **Linting and formatting:** Ruff for Python, run in CI too.

Acceptance for this setup: on a clean machine with only Docker installed, `make up && make import-data && make test` succeeds, and the site loads at `http://localhost:8000`.

## Production on one DigitalOcean Droplet

Production is one Droplet running Docker Compose, updated by GitHub Actions on every push to `main` that passes the tests.

&#91;embedded content: production setup · deploy pipeline, five services, backups\]

Visitors reach Django only through Cloudflare and Caddy; code reaches the Droplet only through tested GitHub Actions runs; backups leave the server every night.

**Server.** Ubuntu LTS with Docker installed. Recommend a size with at least 2 GB of memory (PostgreSQL plus the GeoNames import need it) and check current DigitalOcean pricing before recommending. Add a 2 GB swap file. Provide a `scripts/provision.sh` that Asfand runs once over SSH: creates a non-root `deploy` user, installs Docker, turns on automatic security updates, sets up the swap file and the app folder.

**Cloudflare in front.** Asfand buys the domain on Cloudflare and manages its DNS there, with the proxy on (orange cloud) for the bare domain and `www`. Set SSL/TLS mode to Full (strict), and load a Cloudflare Origin Certificate (free, created in the Cloudflare dashboard, trusted only by Cloudflare) into Caddy, so Caddy does not request its own certificates. Redirect one of `www` or the bare domain to the other; ask Asfand which. Make Caddy trust Cloudflare's IP ranges and pass the real visitor IP (the `CF-Connecting-IP` header) to Django for logs and rate limits. Leave Cloudflare's HTML caching and Rocket Loader (which changes how scripts load) off at launch, and confirm no Cloudflare security setting challenges Googlebot. Write the exact dashboard steps in the README.

**Services in `docker-compose.prod.yml`:** `caddy` (ports 80 and 443, serving the Cloudflare Origin Certificate for `example.com` and `www`), `web` (Gunicorn, 2–4 workers), `db` (PostgreSQL, data on a named volume, not exposed to the internet), `redis`, and `backup` (a scheduled job, below). Every service has a restart policy, a health check and log rotation.

**Deploy pipeline (`.github/workflows/deploy.yml`):**

1. On a pull request or push: lint, run the test suite against PostgreSQL in the CI runner.
2. On push to `main` after tests pass: build the Docker image and push it to GitHub Container Registry (GHCR, GitHub's free image store), tagged with the commit hash.
3. Connect to the Droplet over SSH with a deploy key, pull the new image, back up the database, run migrations and `collectstatic`, restart `web`, then call `/healthz/` and fail the job if it does not answer 200 within 60 seconds.
4. Document a one-command rollback to the previous image tag in the README.

Secrets (SSH key, Droplet IP, `.env` contents, backup keys) live in GitHub Secrets only.

**Staging.** Run a second copy of the stack on the same Droplet as a separate Compose project at `staging.example.com`, with its own database, behind a password (Caddy basic auth), and with an `X-Robots-Tag: noindex` header on every response. Make the Cloudflare Origin Certificate cover both hostnames. Pushes to a `staging` branch deploy there automatically; production deploys only when a pull request from `staging` is merged into `main`. If one Droplet is too small for both copies, ask Asfand whether to size up or start staging only on demand.

**Backups.** Nightly `pg_dump` (a full database export) compressed and uploaded to DigitalOcean Spaces (DigitalOcean's file storage, compatible with Amazon S3), keeping 14 daily and 8 weekly copies. Write `scripts/restore.sh` and test a full restore into the local Docker setup before launch. Mention DigitalOcean's paid weekly Droplet backups as an optional extra.

**Security.** A DigitalOcean Cloud Firewall allowing 80 and 443 only from Cloudflare's published IP ranges (with a script to refresh the list) and 22 (SSH) only from Asfand's IP; SSH keys only, no passwords, no root login. Django production settings: `DEBUG` off, HSTS (forces HTTPS in browsers), secure cookies, a Content Security Policy that allows Google Analytics, the admin at a non-default path, and rate limits on the search API. Require two-factor login for the Django admin (for example with django-otp), because the admin controls which pages Google sees. Turn on Dependabot security alerts and run pip-audit (a check for known vulnerabilities in Python packages) in CI.

**Monitoring.** DigitalOcean's free uptime check on `/healthz/` with email alerts, plus memory and disk alerts on the Droplet. Ask Asfand whether he wants Sentry (error tracking with a free tier); do not add it without his yes.

## Analytics, sharing, calendar file and widget

**Google Analytics 4 with consent.** Load GA4 only through Google Consent Mode v2 (Google's required way to respect a visitor's cookie choice in the EU and UK), with analytics storage denied until the visitor accepts. Show a small, plain consent banner with equal Accept and Reject buttons, remember the choice, and add a "Cookie settings" link in the footer to change it. Ask Asfand whether to show the banner to everyone (simplest) or only to EU, UK and Swiss visitors. The measurement ID comes from an environment variable; with none set, no analytics code loads. Send these events: `city_added`, `slot_selected`, `typed_time_converted`, `calendar_link_clicked`, `ics_downloaded`, `widget_code_copied`. The privacy page lists GA4, the cookies it sets and how to opt out.

**Calendar file.** `/ics/` returns a valid `.ics` file (the standard calendar format) for a start and end time in UTC and an optional title, with the local time in every listed city written into the description. Validate inputs, cap the title length, never store anything, and mark the endpoint `noindex`.

**Share and schedule panel.** Next to the selected slot, offer these actions. Each fills in a title, the slot, and every listed city's local time. Check each service's current link format before building, because these formats change.

- **Google Calendar:** a pre-filled event link.
- **Outlook (personal):** a compose-event link on outlook.live.com.
- **Outlook (work or school):** the same kind of link on outlook.office.com, because Microsoft 365 work accounts don't open outlook.live.com links.
- **Apple Calendar and other apps:** the .ics download.
- **Gmail:** a link that opens a new Gmail message with subject and body filled in.
- **Any email app:** a `mailto:` link with subject and body.
- **WhatsApp:** a share link with the times as text.
- **Copy as text:** the copy button from the prototype.
- **Link to this slot:** a short URL that restores the cities, date, start time and length, for example `/meeting/?c=khi,lon,nyc&d=2026-12-07&t=09:00Z&len=60`. It opens the planner with that slot selected and a line giving each person's local time. It is `noindex`, with its canonical tag pointing to `/meeting-planner/`.

Track each action in GA4 as a `share_clicked` event with a `method` parameter (for example `gmail`, `outlook_work`, `slot_link`).

**Embeddable widget.** `/embed/clock/` is a lightweight page that other sites load in an iframe (a page shown inside another page). Settings in the query string: up to 6 cities, 12 or 24-hour format, light, dark or automatic theme. It shows live clocks, a small "Powered by example.com" link back, and no analytics cookies. Only `/embed/` may be framed by other sites (relax `X-Frame-Options` and set `frame-ancestors *` for that path alone). `/widget/` is the indexable page where visitors pick cities, preview the widget and copy the embed code.

## Testing and acceptance criteria

Time maths is where this site can be silently wrong, so it gets the most tests.

**Shared time fixture.** `tests/fixtures/time_cases.json` lists instants and zones with the expected local time, offset and weekday. Both the Python code and the planner's JavaScript run against it. It must include:

- Zones with 30 and 45-minute offsets: Kolkata (+5:30), Kathmandu (+5:45), Adelaide (+9:30 or +10:30), St. John's (−3:30 or −2:30).
- The skipped hour and the repeated hour on clock-change days in New York, London and Sydney.
- A southern-hemisphere zone (Santiago or Sydney) and a zone without daylight saving (Karachi, Dubai, Phoenix).
- Crossing midnight and the date line (Auckland against Honolulu).

**Unit tests:** weekend logic per country and per-city overrides, the best-time finder (full overlap, partial, none, all-weekend days), the typed-time parser ("3pm Dubai tomorrow", "noon Tokyo", "14:00 NYC Mon", invalid input), slug generation and collisions, the importers (idempotent on a second run), sitemap counts per type, the .ics output.

**Page tests:** every page type returns 200 with the right title, canonical tag and robots setting; published pages are indexable and in the sitemap, unpublished pages return 404 and are linked from nowhere; cached pages contain no baked-in current time; every indexable page has its answer sentence and Q&A block in the server HTML; robots.txt matches the crawler setting.

**Browser tests (Playwright):** the home page loads, add a city, drag to select a slot, every share action builds the right link, the .ics download works, a slot link reopens the same cities, date and time, the consent banner blocks GA4 until accepted, no layout overflows at 375 px wide, and an automated accessibility scan (axe) passes on every page type.

**Launch is done when:**

- [ ] All tests pass in CI, and Lighthouse mobile performance is at least 90 on the home, a city and a pair page.
- [ ] Every wave-1 page is in the sitemap and returns 200 over HTTPS through Cloudflare; no other generated page is in the sitemap or reachable.
- [ ] A push to `main` deploys automatically, and the rollback command was tried once.
- [ ] A backup was restored successfully into the local setup.
- [ ] Asfand approved the weekend table, the abbreviation pairs, the top-city list and the wave-1 page list.
- [ ] The README runbook lets him do everything above without your help.

## Phases and stop points

Build in eight phases; the four marked STOP wait for Asfand's answer before you continue.

1. **Phase 0, check and ask (STOP).** Read this brief and the prototype. Confirm current versions, GeoNames files and licence, and Droplet sizes. Present the three frontend options. Ask the open questions: consent banner for everyone or only EU/UK/Swiss visitors, whether to add Sentry, www or the bare domain as the main address, and whether to allow AI training crawlers. Ask for the brand name too: it appears in structured data, link previews and the About page, so it is needed before Phase 4. List anything in this brief you think is wrong.
2. **Phase 1, skeleton.** Django project with a custom user model, settings split, Dockerfile, local Compose, Makefile, `.env.example`, a CI workflow running lint and tests, `/healthz/`.
3. **Phase 2, data (STOP).** City model and importers, search API with `pg_trgm`, the three CSV tables with sources, the shared time fixture and the Python time module passing it. Stop with the weekend table, the \~200 abbreviation pairs, the top-city list and the proposed wave-1 list of 100–200 pages for review.
4. **Phase 3, planner.** Port the prototype's planner to the chosen frontend: grid, best-time finder, weekends, clock-change warnings, typed input, per-city settings, city search against the API, state in the address and local storage. Its JavaScript passes the shared fixture.
5. **Phase 4, pages and SEO.** City, city-pair and zone-pair pages, static pages, titles and descriptions, structured data, sitemaps, robots rules, caching tied to clock changes, internal links, and the published flag, waves and release\_wave command, the technical SEO checklist, and the AEO answer sentences and Q&A blocks.
6. **Phase 5, extras.** The share and schedule panel, the .ics endpoint, the slot link, the embeddable widget and its page, GA4 with Consent Mode and the banner, the privacy page.
7. **Phase 6, production (STOP).** Production Compose with Caddy behind Cloudflare, the provisioning script, the deploy workflow, backups and the restore script. Stop and give Asfand the setup checklist below before touching any server; deploy only after he confirms each item is done.
8. **Phase 7, launch (STOP).** Run the acceptance list, then hand Asfand the post-launch steps: verify the domain in Google Search Console and Bing Webmaster Tools, submit the sitemap index to both, confirm in Cloudflare that search and answer crawlers get through, connect GA4, and release later waves only by the 70%-indexed rule in Staged release to Google.

## What Asfand provides

The agent cannot create accounts or pay for anything, so these are Asfand's tasks; the agent should give him this list again at Phase 6.

Before starting:

- [ ] Docker Desktop installed locally, and Git.
- [ ] A new private GitHub repository, with Claude Code given access to it.
- [ ] The prototype saved at `reference/overlap-prototype.html`.

Before Phase 6 (production):

- [ ] A brand name and a matching domain bought on Cloudflare, replacing `example.com` in `.env`, with Cloudflare DNS records pointing at the Droplet, proxy on (an A record for the bare domain and for `www`).
- [ ] A DigitalOcean account with a Droplet created from the size the agent recommends, and his SSH key added to it.
- [ ] A DigitalOcean Spaces bucket and its access keys, for backups.
- [ ] A DigitalOcean Cloud Firewall set up as the agent describes.
- [ ] GitHub Secrets filled in from the agent's list (SSH deploy key, Droplet IP, production `.env` values, Spaces keys).
- [ ] A Cloudflare Origin Certificate and its private key, created in the Cloudflare dashboard, with SSL/TLS mode set to Full (strict).

Before Phase 7 (launch):

- [ ] A Google Analytics 4 property and its measurement ID.
- [ ] Google Search Console and Bing Webmaster Tools access for the domain.
- [ ] A contact email for the contact and privacy pages.
