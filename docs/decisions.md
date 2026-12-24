# Decisions

Dated record of choices made for this project and the reason for each.

## Phase 0 answers (4 December 2026)

| Question | Decision |
| --- | --- |
| Frontend | Option 1: Django templates, Tailwind CSS (standalone CLI, no Node.js), plain JavaScript modules |
| Consent banner | Shown to every visitor |
| Sentry | Not added |
| Main address | `www` (`www.example.com`); the bare domain redirects to it. Changed from the bare domain on 7 December 2026 (Asfand), before launch |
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
- **django-otp**: two-factor login for the admin (the brief asks for it; it names this
  package). Authenticator-app codes (TOTP) only.
- **segno**: draws the QR code `add_totp` prints in the terminal, so setting up the
  authenticator app is a scan, not typing a 32-letter key. Pure Python, no dependencies.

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
- **Copy times, Google Calendar and Outlook links were the prototype's.** Phase 5 replaced
  them with the full share panel, and the analytics stub with consent-gated GA4.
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

## Implementation choices (Phase 5: sharing, calendar file, widget, analytics)

- **Link formats** (checked 5 December 2026; none is an official, versioned API, so a broken
  link is the first thing to check if someone reports one):
  - Google Calendar: `calendar.google.com/calendar/render?action=TEMPLATE&text=&dates=START/END&details=`,
    times as `20261207T090000Z`.
  - Outlook: `outlook.live.com/calendar/0/action/compose?rru=addevent&subject=&startdt=&enddt=&body=`
    for personal accounts and the same path on `outlook.office.com` for work or school
    accounts. Times in ISO UTC. The older `/deeplink/compose` path is reported to fail.
  - Gmail: `mail.google.com/mail/?view=cm&fs=1&su=&body=`.
  - Email: `mailto:?subject=&body=` (spaces as `%20`, not `+`).
  - WhatsApp: `wa.me/?text=` (no number: WhatsApp asks whom to send it to).
  The builders are in `static/js/planner/share.js`; a browser test checks every link.
- **Every message carries** the title (default "Meeting", at most 100 characters), each
  city's date and local time, and the slot link.
- **Slot links use slugs**: `/meeting/?c=karachi,london,new-york&d=2026-12-07&t=09:00Z&len=60`
  (date and time in UTC, length 15 minutes to 24 hours). The brief's example uses short codes
  (`khi,lon`); slugs need no new table, never change, and read clearly in the link. The page
  is `noindex` with its canonical tag on `/meeting-planner/`. It writes each city's time in
  the HTML and opens the planner with the slot selected, without replacing the visitor's own
  saved list. The planner works in whole hours, so a hand-made link starting at :30 is
  shown as the hours that contain it, and the page says so.
- **`/ics/`** builds the file from the address (`start`, `end` as `2026-12-07T09:00Z`, `title`,
  `c`), stores nothing, answers `400` with a reason for bad input, and is `noindex` and
  disallowed in `robots.txt`. Times are UTC (`DTSTART:...Z`), so every calendar app converts
  them; each city's local time is in the description. Lines are folded at 75 octets and text
  is escaped per RFC 5545.
- **GA4 uses Consent Mode v2 in its basic form**: Google's script is not requested at all
  until the visitor presses Accept (the advanced form would load it at once and send
  cookieless pings). Defaults are denied for all four consent types; Accept updates
  `analytics_storage` to granted. The banner is shown to everyone (Phase 0 answer), with
  equal Accept and Reject buttons; the choice is kept in local storage (`consent.v1`), and
  "Cookie settings" in the footer reopens it. Rejecting after accepting deletes the `_ga`
  cookies. With no `GA4_MEASUREMENT_ID` there is no banner and no analytics code.
  `consent.js` is a plain file, not inline code, so the Phase 6 Content Security Policy can
  forbid inline scripts.
- **Events**: `city_added`, `slot_selected`, `typed_time_converted`, `calendar_link_clicked`
  (with `method`), `ics_downloaded`, `widget_code_copied`, and `share_clicked` with `method`
  (`google`, `outlook`, `outlook_work`, `ics`, `gmail`, `email`, `whatsapp`, `copy`,
  `slot_link`). Nothing is sent before consent.
- **The widget** (`/embed/clock/?c=london,dubai&fmt=24&theme=dark`): up to 6 cities, 12 or
  24-hour, light, dark or automatic theme. It is the only path that may be framed:
  `X-Frame-Options` is removed there and `Content-Security-Policy: frame-ancestors *` is set;
  every other page keeps `DENY`. It loads one small CSS file and `clock.js`, no analytics and
  no cookies, and is `noindex` (it is content for other sites). Like other pages it is cached
  until the next clock change of a zone it shows. Unknown options fall back to defaults; a
  `c=` naming no known city is `404`.
- **`/widget/`** is a wave-1 page (now in `pages/registry.py`) with the builder, a live
  preview, the code and four questions. Without JavaScript it shows the default cities and
  their code.

## Changes after Phase 5 review (5 December 2026)

- **Zone abbreviations are rows of their own** (Asfand: searching GMT should give GMT, not
  only London). Typing an abbreviation offers the zone first, then its city:
  "PST · Time zone, Pacific Standard Time, always UTC−8" and "Los Angeles · City, on PST
  part of the year". A standard or daylight abbreviation is a fixed offset by definition,
  so its row never changes: whole hours use IANA's `Etc/GMT±N` zones (sign reversed:
  `Etc/GMT+8` is UTC−8); other offsets use a real zone that keeps the offset all year
  (IST → Asia/Kolkata, ACST → Australia/Darwin). An offset no IANA zone keeps all year
  (Newfoundland's NST, −3:30) uses a plain fixed offset written `UTC-03:30`, which
  `timemath` and the planner accept as a zone with no clock changes. ET, CT, MT and PT follow their zone through clock
  changes. Shared meanings get one row each: "AST (Atlantic)", "AST (Arabia)". Only the
  primary or shared meaning of an abbreviation is offered (IST is India; Israel and Ireland
  are found by name). Row slugs start with `tz-` (`#london,tz-pst`) and work in slot links
  and calendar files. A zone has no country, so its weekend is Saturday–Sunday, changeable
  in the row's settings. Code: `zones/rows.py`.
- **Cached search results now include the release** in their key, like pages, so a deploy
  never serves results built by older code.
- **The date box keeps a light colour scheme** in dark mode: it is white, and in dark mode
  the browser drew its calendar button white too, so the button was invisible. A click
  anywhere in the box now opens the calendar.
- **API requests carry the data version** (`&v=` from a `data-version` meta tag: the
  search version, release and tzdata version). Browsers keep API answers for an hour; without
  the version, a visitor who searched "GMT" before the zone rows existed kept getting the old
  answer from their browser cache.
- **City-pair pages put the planner near the top** (Asfand, 5 December 2026): heading,
  answer, clocks and the time difference first, then "Plan a meeting", then the conversion
  table, best meeting time, weekends, related links and the questions.

## Hour grid redesign 1a (5 December 2026)

Asfand chose direction 1a ("Polish: same grid, more room") from
`reference/Hour Grid Redesign (standalone).html`, before Phase 6. Same structure and
behaviour; only the look and some labels changed.

- **Hour tiles with gutters** instead of cells divided by hairlines. The hour is larger,
  with am/pm (or the minutes, in 24-hour mode) under it.
- **Every cell shows its hour**, so 12 am and 12 pm always appear. A new day is marked by a
  small date tag ("Sun 6 Dec") above its first hour and a dark rule on that tile, instead of
  replacing the hour with the weekday.
- **Quieter bands**: night, twilight and daytime are toned down so working hours (gold)
  stand out. The text colours keep at least 4.5:1 contrast (the axe scan checks).
- **City column**: the gap to home is a pill ("Home", "+1h", "−10h"), with the city's
  current time under the name.
- **An hour ruler in home time**, pinned to the top of the grid's box. The box is now at most
  470px tall and scrolls; a page-level sticky header is not possible because the box already
  scrolls sideways. The ruler is hidden from screen readers, which get each hour from the Fit
  row's headers.
- **The grid's band is wider** (1360px instead of 1240px) and columns are at least 46px, so
  the full day fits on a wide screen without scrolling sideways.
- Not carried over from the design: its "Selected: …" line under the grid, because the
  Selected slot panel already says the same.
- **Calendar and send links above the grid** (Asfand, 5 December 2026): the four "Add to a
  calendar" links and the three "Send the times" links (Gmail, Email, WhatsApp) for the
  selected slot also sit above the hour grid, so a slot can be saved or sent without
  scrolling to the panel. The Selected slot panel keeps its own. Both sets send the same GA4
  events (`share_clicked`, `calendar_link_clicked`, `ics_downloaded`).
- **Copy buttons above the grid too** (Asfand, 5 December 2026): "Copy times" and "Copy
  link to this slot" join the row above the grid. Each set of copy buttons has its own status
  line, so "Times copied." appears beside the button that was used.

## Light and dark switch (5 December 2026)

Asfand asked for a light/dark toggle. A "Light | Dark" switch in the site header overrides
the system setting; until the visitor picks one, the site follows the system as before.

- `static/js/theme.js` sets `data-theme` on `<html>` and keeps the choice in local storage
  (`theme.v1`, listed on the privacy page). It is a small file loaded in `<head>` without
  `defer`, so a saved choice applies before the page is drawn (no flash of the other theme),
  and it is a file rather than inline code, for the Phase 6 Content Security Policy.
- Tailwind's `dark:` variant is redefined in `assets/css/site.css` to follow `data-theme`,
  falling back to the system setting; `color-scheme` on `<html>` follows the choice too, so
  the planner's `light-dark()` colours and the browser's own controls switch with it.
- The switch starts hidden and is shown by the script, because without JavaScript it could
  do nothing. Two states only (no "System" button): clearing site data returns to the
  system setting.
- The embeddable widget keeps its own `theme` setting and is not affected.

## Home page and planner redesign, v1 (5 December 2026)

Asfand asked for `reference/Overlap Home Page (standalone-v1).html` to be built. It replaces
the planner's dark header band and restyles the whole site; every feature, id and behaviour
of the planner stays.

- **Site-wide**: a light grey page (`#f6f7fb`) with white cards; dark mode uses the same
  layout with dark cards. The header is translucent and stays at the top on screens 768px
  and wider (on a phone it would take too much room). It has a small logo mark, page links
  with the current page highlighted, a city search with an icon (Enter searches; the button
  is for screen readers), and the light/dark switch with sun and moon icons. The footer is
  one row of links and the data credits.
- **Planner layout, top to bottom**: heading; a card with the selected slot, a fit pill,
  the am/pm–24h switch and the share buttons; a card with "Convert a time" and "Add a city"
  (with "N of 12"), and the examples as buttons that convert themselves; the grid in a card
  with the day, the week strip, the week arrows and "Pick a date" on top; the legend; the
  Selected slot and Best times panels; clock changes in two columns.
- **Share buttons are icons** (the design's default "Icons only" style) with each service's
  name as the accessible name and tooltip. Brand icons are from Simple Icons (CC0); Outlook
  is a blue "O" square, as in the design. After copying, a copy button shows "Copied" for a
  moment; the status line is read out by screen readers and only becomes visible if the
  browser blocks copying. The buttons are shared in `templates/planner/_share_buttons.html`.
- **Best times** show "Select" or "Selected" and highlight the window that is selected.
- **The pinned hour ruler from 1a is gone**: the design puts the day and week strip in that
  place. The day and home city sit in the strip's corner.
- **Home page links**: cities and zone converters as chips in two cards side by side; the
  city pairs (about 70) in a full-width card with the links in columns, because in a third
  of the width that list ran far below the others.

Changed from the design, on purpose:
- **Controls are at least 44px** (the brief), where the design used 28–40px: day buttons,
  arrows, length buttons, icon buttons, the switches and the inputs.
- **No web fonts**: the design loads Inter from Google Fonts. The site keeps the system font
  stack, which avoids a request to Google on every page and keeps the Phase 6 Content Security
  Policy simple. Self-hosting Inter (OFL licence) is possible later.
- **The brand shows `SITE_NAME`** (still `example.com`), not "Overlap": the brand name has
  not been decided.
- **The help line under the legend keeps the keyboard hint.**
- **City-pair pages: clocks and time difference in a card** (Asfand, 6 December 2026). The
  H1 and the answer sentence stay at the top ("answer first" in the brief, kept on purpose).
  The live clocks, the "Time difference" points and the updated date moved into a card
  titled "<A> to <B> time" under the planner's Best times panel
  (`templates/pages/_pair_facts.html`, passed to the planner as `planner_extra`).
- **Zone-pair pages show the planner** (Asfand, 6 December 2026), like city-pair pages: the
  H1 and answer first, then the planner with the pair's zones as its rows (`tz-ist`,
  `tz-pst`; both meanings for a shared abbreviation, so `/ast-to-ist/` opens with AST
  Atlantic, AST Arabia and IST), then the meanings, tables, links and questions. Each zone
  meaning now carries its planner row (`Meaning.row`, from `zones.rows.row_slug`).
- **No "Plan a meeting" block above an embedded planner** (Asfand, 6 December 2026). On city
  pairs, zone pairs and shared slot links (`/meeting/`) the planner now starts with its
  selected-slot card: the heading, the "Drag across the hours…" intro and the "Open in the
  full meeting planner" line were redundant next to the grid (`planner_bare=True`). The link
  to the full planner, with the page's cities, moved into the note at the foot of the
  planner ("open the full meeting planner to keep a list"), where it was already mentioned.
  The home and meeting-planner pages keep the block, because it holds their H1.
- **Make home and Remove beside each city's name in the grid** (Asfand, 6 December 2026), as
  small icon buttons (house over cross, 26px) at the right of the name column, which keeps
  its 210px. They are below the brief's 44px on purpose (Asfand found 44px buttons and a
  270px column too big): WCAG 2.5.8 exempts a target whose function a full-size control on
  the same page also offers, and the city dialog's buttons do; the touch-target test skips
  `.ra-b` for that reason. No home button on the home row, and no Remove when only one city is
  left. They repeat the city dialog's buttons, which stay: the row buttons are out of the
  tab order and hidden from screen readers (so moving along a row does not read them out
  each time), and keyboard and screen-reader users reach both actions through the dialog
  from the city's name as before. On phones (600px and narrower) the 118px name column has
  no room for them, so they are hidden there and the dialog is the way in.
- **Home page links grouped** (Asfand, 6 December 2026). The home page still links every
  wave-1 page (the brief), but as groups, not a wall of pills and an 80-line list: cities by
  continent (GeoNames' continents, so Istanbul is under Asia), zone converters by the zone
  they start from ("PST to: IST · EST · CST…"), and city pairs by the city they start from
  ("London to: New York City · Dubai…"). Each link shows only the destination; hidden words
  give it its full name ("London to New York City time"). The links run as a line of text,
  so WCAG 2.5.8's inline exception covers their height; on phones the lines are spaced
  wider for tapping.
- **Home page link groups collapsed** (Asfand, 6 December 2026): the three groups are closed
  `<details>` bars (title, count, chevron), one under the other, and open on a click. The
  links stay in the HTML, so the brief's "home page links to every wave-1 page" still holds
  and search engines read them (Google indexes text in closed sections; it may weigh it a
  little less than open text). Find in page (Ctrl+F) opens a closed group in Chrome.
- **No "Clock changes ahead" section or foot notes under the planner** (Asfand, 6 December
  2026), on every page. City pages still list each city's clock changes for the next 12
  months and pair pages say how the gap changes, so the facts are still on the site. The
  foot notes went too: the note on where the list is kept, the weekend note, the link to the
  full meeting planner on embedded planners, and the "IANA time zone database, version …"
  line (the version stays on /how-it-works/). One line is kept, hidden: if the zone API
  cannot be reached, a warning says the times come from the browser's own rules (the
  brief's accuracy safeguard: old devices carry outdated rules).
- **No staging server** (Asfand, 6 December 2026). The brief's staging copy
  (`staging.example.com`, a `staging` branch, production only from a merged staging pull
  request) is dropped for Phase 6: a simple site does not need it. Production deploys from
  `main` after the tests pass in GitHub Actions. What stands in for staging: the local Docker
  setup and the e2e tests before merging, a database backup before every migration, the
  `/healthz/` check that fails a bad deploy, and the one-command rollback to the previous
  image. One copy of the stack also means a 2 GB Droplet is enough, and the Cloudflare Origin
  Certificate needs only the bare domain and `www`.
- **More contrast in light mode** (Asfand, 6 December 2026), from his list of colour
  changes: secondary text #585d75 → #3d4159, body text #3d4159 → #262a40, faint labels
  #9da1b8 → #6b7088, card borders #e3e5ef → #c9ccdb, light dividers #eceef5 → #d6d9e4,
  other dividers and fills #eef0f6 → #dde0ea, page background → #e6e8f0, subtle fills
  #f6f7fb → #eceef4, header rgba(236,238,244,.94). Dark mode is unchanged.
- **Light mode darkened again** (Asfand, 6 December 2026), second pass: secondary text
  #2a2e45, body text #181b2e, faint labels #4a4f66, card borders #a9adc2, light dividers
  #bcc0d1, other dividers and fills #c3c7d6, page #dadde8, subtle fills #e2e4ec, header
  rgba(226,228,236,.95). ("Muted labels" #4f546b → #363a52 is not used anywhere.)
- **Week strip days**: date on top, detail (cities in working hours · hours) underneath,
  44px tall, so both lines always show; side padding 4px (was 6px) for more text room in
  the narrow 74px days.
- **Inputs inside the grid card; share buttons in the slot row** (Asfand, 6 December 2026).
  The separate card with the converter, the add-city box and the "Try 9:30 London…"
  examples is gone. The add-city box (left) and the converter (right, a little wider) are
  the first row of the grid card, above the week strip, at 32px tall. That is below the
  brief's 44px on purpose; it meets WCAG 2.5.8's 24px (AA), and the touch-target test checks
  24px for that row. The examples are gone, but the line under the boxes still shows a
  conversion's answer or error; it is empty, and takes no space, until then. On phones the
  two boxes stack and their text stays 16px, because iPhones zoom into smaller text boxes.
  The grid card no longer clips its content (that would cut off the city suggestions); the
  grid's scroll area rounds the bottom corners instead. In the card above the grid, the
  slot, the calendar, send and copy groups and the am/pm switch share one wrapping row.
  The share groups and the switch sit together at the right of that row and wrap as one
  block, so on a narrower screen they move under the slot together.
- **No data log or owner's name on the public pages** (Asfand, 6 December 2026). How it
  works no longer shows the data log: its "By" column named people. `docs/data-log.md` is
  still kept, for the project only. The About and Contact pages show no name unless
  `SITE_OWNER` is set; it is empty by default. This drops two things the brief asked for
  (a public dated log, and an About page naming the person behind the site, for E-E-A-T).
- **One planner page: the home page** (Asfand, 6 December 2026). The home page and
  `/meeting-planner/` showed the same planner, so Google would treat them as duplicates.
  `/meeting-planner/` now redirects permanently (301) to `/`; a city list after `#` carries
  over. Every link points to `/`; the header's "Meeting planner" link is gone (the logo leads home); a shared
  slot (`/meeting/`) has `/` as its canonical address; the page is gone from the registry,
  so it leaves the sitemap and llms.txt. Its "How to use the planner" section moved to the
  home page. A world-clock home page (the planner kept on its own page) was tried and dropped.

## Phase 6: production (8 December 2026)

- **Domain: worldtimetally.com** (Asfand, 8 December 2026), registered on Cloudflare. The main
  address is `https://www.worldtimetally.com`; `worldtimetally.com` redirects to it (Caddy,
  301). The domain lives only in production settings (`PRODUCTION_ENV`); local development
  and the tests keep `www.example.com`.
- **Site name "World Time Tally"** in `deploy/production.env.example` (`SITE_NAME`), shown in
  the header, titles and structured data. Assumed from the domain; to be confirmed by Asfand.
- **Versions checked today**: Caddy 2.11.9, django-otp 1.8.0, segno 1.6.6, GitHub Actions
  (checkout v7, docker login v4, build-push v7, setup-buildx v4, delete-package-versions v5).
  Docker supports Ubuntu 26.04 LTS; the provisioning script works on 24.04 and 26.04.
  GitHub's Container Registry is free for storage and transfer at present, also for
  private images; the workflow keeps the newest 15 images anyway.
- **SSH from GitHub Actions through a firewall that allows only Asfand's IP.** The brief
  asks for both, and they conflict: GitHub's runners have no fixed addresses. The deploy job
  adds its runner's IP to the DigitalOcean firewall for port 22 and removes it at the end
  (also when the deploy fails), with a token limited to firewall changes. SSH stays closed
  to everyone else, and keys only.
- **Everything production needs comes from GitHub Secrets on every deploy**: `.env`
  (`PRODUCTION_ENV`), the Cloudflare Origin Certificate and its key. Nothing is edited by
  hand on the server, and a new Droplet needs only `provision.sh` and a deploy.
- **The deploy backs up the database before migrating**, and if `/healthz/` (through Caddy)
  does not answer 200 within 60 seconds it puts the previous image back and fails the job.
  `scripts/deploy.sh rollback` is the one-command rollback; both were tried in the local
  rehearsal below. `RELEASE` is the image's commit, so each deploy starts with a fresh page
  cache.
- **Backups**: a `backup` container built on the server from `postgres:18` (the same
  `pg_dump` version as the database) and Debian's `rclone`, which uploads to Spaces. Nightly
  at 02:30 UTC into `daily/` (14 kept) and, on Sundays, `weekly/` (8 kept); `manual/` (10
  kept) for the copy each deploy and each restore makes first. Dumps are PostgreSQL's custom
  format, checked by reading them back before upload. The container reports unhealthy after
  a failed night; an optional `BACKUP_PING_URL` (healthchecks.io or similar) gives an email
  when a night is missed, which DigitalOcean's monitoring cannot see.
- **Caddy trusts `CF-Connecting-IP` only from Cloudflare's ranges** (`deploy/cloudflare-ips.caddy`,
  refreshed by `scripts/cloudflare_ips.py`, which also updates the firewall), and passes the
  visitor's IP to Django as `X-Real-IP` (`CLIENT_IP_HEADER`, the default in production).
  Access logs are JSON, kept 30 days, for `scripts/crawler-report.sh` (the brief's weekly AI
  crawler count). They hold visitors' IP addresses; the privacy page now says logs are kept 30 days
  and that Cloudflare delivers the site.
- **Content Security Policy** (`core.middleware`, every environment, so the browser tests
  see it): scripts only from the site and Google Analytics' documented hosts, no inline
  scripts (JSON structured data is not run, so it is allowed), no plugins, no framing except
  the widget (`frame-ancestors *` there). Inline styles stay allowed: the planner sets bar
  heights and grid positions in `style` attributes, and moving them to classes is not worth
  it for the small risk. A browser test checks that no page breaks the policy.
- **Two-factor login for the admin in production** (`ADMIN_REQUIRE_2FA`, on by default in
  production settings, off locally). The admin keeps its instance and registrations; its
  class adds django-otp's check. `add_totp` prints a QR code for an authenticator app.
- **Redis is a cache only** in production: 128 MB, least-used keys dropped, nothing written
  to disk.
- **Caddy starts with web, not after web is healthy.** Found in the rehearsal: when Caddy
  waited for a healthy web, a broken release made `docker compose up` fail before the deploy
  script could put the previous release back.
- **Dependabot** also watches the backup image and the Compose files (Caddy, PostgreSQL,
  Redis), but never proposes a new PostgreSQL major version: that needs a dump and restore.
- **Local rehearsal, 8 December 2026.** The production stack ran on Asfand's computer with a
  local image registry, a local S3 server standing in for Spaces and a self-signed
  certificate: first deploy, deploy with backup and migration, a broken release reverted
  automatically, `rollback`, a nightly backup, `restore.sh production latest` and by name,
  and `restore.sh local` into the local Docker setup (the local database was saved first
  and put back). Bare domain to `www` 301, security headers, a faked `CF-Connecting-IP`
  ignored, the admin only at its secret path with the second-factor login, and the crawler
  report were checked. Not tested: real Cloudflare, Spaces, the DigitalOcean firewall API and
  GitHub Actions itself; the first real deploy will test them.
- **Backups off at launch** (Asfand, 8 December 2026): no Spaces bucket. With
  `BACKUP_S3_BUCKET` empty the backup container waits and reports healthy, deploys skip the
  pre-migration backup, and a production restore saves the current database to
  `/srv/timezone/restore/` first. The brief's nightly off-server backups are therefore not in
  use; the database is mostly rebuildable (GeoNames, the tables in `data/`, waves released
  again in the same order), but publishing dates, admin users and their authenticators would
  be lost with the Droplet. Filling in the four `BACKUP_S3_` settings turns backups on.

## Deploying from the server (9 December 2026)

Asfand asked for the way his last project worked: push to GitHub, then pull and deploy
from the server. This replaces the GitHub Actions deploy above (the brief's "push to main
deploys automatically").

- **`/srv/timezone` is a git clone** of the repository, read with a read-only GitHub deploy
  key that belongs to the server. `scripts/deploy.sh` runs `git pull`, builds the image on
  the server (`worldtimetally-web:<commit>`), migrates, restarts and checks `/healthz/`,
  putting the previous release back if the check fails. Rollback and status work as before;
  images of the last 5 deploys stay on the server. Starting containers never builds, so a
  missing old image fails loudly instead of being rebuilt from newer code.
- **No production secrets in GitHub.** `.env` and the Cloudflare certificate live only on
  the server (git and Docker ignore them). The GitHub secrets and variables made for the
  deploy workflow, and the DigitalOcean token's use there, are no longer needed; SSH no
  longer needs opening to GitHub's runners, so the firewall stays as set up: SSH from
  Asfand's IP only.
- **GitHub still runs the tests** (`ci.yml`) on every pull request and push to `main`; run
  `scripts/deploy.sh` after they pass. No image registry is used.
- Rehearsed locally (a local repository standing in for GitHub): first deploy, a second
  deploy through `git pull`, rollback.

## Launch (9 December 2026)

- **Live at https://www.worldtimetally.com**, deployed from the server with
  `scripts/deploy.sh`. Data imported with `import_data`; wave 1 released: 147 pages, the
  approved `data/wave1.csv` less `/meeting-planner/` (now a redirect to `/`). The sitemap
  index (147 URLs) was submitted to Google Search Console the same day.
- Checked from outside after release: wave-1 pages answer 200, unpublished pages 404, the
  bare domain redirects to `www`, robots.txt and security headers are served, and
  Bingbot, OAI-SearchBot, GPTBot, ClaudeBot and PerplexityBot get 200 through Cloudflare.
- **Admin two-factor login turned off** (Asfand, 9 December 2026): `ADMIN_REQUIRE_2FA=false`
  in the server's `.env`; the admin asks for username and password only. The brief asked
  for two factors. The admin stays at its hidden address (`DJANGO_ADMIN_URL`), which with a
  long unique password is now its main protection. Deleting that line and running
  `scripts/deploy.sh` turns the code back on; the authenticator already set up still works.

## SEO fixes, December 2026 (10 December 2026)

From the technical SEO check of 10 December 2026 and `seo.md`. Asfand approved each fix
before it was built.

### Fix 1: hold back same-zone twins

- **Same-zone twin:** a city pair whose first cities keep the same time and whose second
  cities keep the same time, with the same weekend days on each side. Every figure on the
  page repeats the other pair; only a city name changes (/new-york-to-delhi/ and
  /new-york-to-mumbai/ were 100% identical once the name was swapped).
- **"Keeps the same time" compares offsets, not zone names:** the offset now and every
  clock change in the next 12 months (`Clocks` in `pages/publishing.py`). America/Toronto
  keeps the same time as America/New_York, and Asia/Hong_Kong and Asia/Manila as
  Asia/Singapore, so /london-to-toronto/ repeats /london-to-new-york/. Comparing names
  would miss these, and in later waves London to Paris, Berlin, Madrid, Rome and Amsterdam.
- **One page per group stays: the one with the lowest priority number.** In wave 1 that
  holds 16 of the 70 city pairs (both directions of London–Delhi, New York–Delhi,
  London–Lahore, Dubai–Lahore, London–San Francisco, London–Toronto, Delhi–Toronto and
  London–Hong Kong).
- **`hold_pages` compares published pages only** (Asfand, 10 December 2026). Applied to all
  9,900 pair rows, the rule would have held 5 live pages, such as /new-york-to-manila/,
  because unpublished pages that outrank them, such as /new-york-to-singapore/, have the
  same clocks. Unpublished rows are left alone; later waves are guarded instead:
  `plan_wave` passes over any page that would repeat a live page or an earlier page of the
  same wave, so a live page always wins its group.
- **Held pages** (`Page.held`, `Page.held_reason`) are unpublished and return 404, like any
  unpublished page, and keep their `wave` and `published_at` for history. `Page.is_live`
  and `PageQuerySet.live()` both exclude them, in case one is published again by hand.
  No redirect for a twin: it is about another city, so sending a Delhi visitor to the
  Mumbai page would mislead.
- **`HOLD_SAME_ZONE_TWINS`** (default true) switches the twin rule off. Leave it on: the
  extra facts planned in fix 3 differ between twins only in sunrise and sunset.
- To undo: `Page.objects.filter(held_reason="same-zone twin").update(held=False,
  held_reason="", published=True)`, then `bump_pages_version()`, with the setting off.

### Fix 2: one direction of each pair, the other redirects to it

- **Both directions repeated each other:** /london-to-new-york/ and /new-york-to-london/ shared
  96–99% of their words, so wave 1's 70 city pairs covered only 35 pairs of places, and its
  30 zone pairs 15.
- **One page per group, the reverse included.** A group is now both directions of a pair
  and, for city pairs, every same-zone twin of either direction (the two sides in either
  order); the page with the lowest priority number stays. A held page is a "reverse" if it
  is the page that stays with its two places swapped, otherwise a "same-zone twin". Wave 1:
  58 held (27 city pairs reverse, 16 city pairs twin, 15 zone pairs reverse), 89 indexable
  (7 static, 40 cities, 27 city pairs, 15 zone pairs). Applied in one pass, the two rules
  can never leave both directions of a pair held while a page for them should stay.
- **A 301 (permanent redirect), not noindex.** `pair_page` sends a request for a held
  direction to the live one. With noindex, every pair page would link to a page Google is
  told to drop. A held twin's other direction is held too, so it stays 404. Staff still
  get the preview of the held page itself.
- **City pages link pairs from either side**, in priority order, at most 10, each named in
  its own order ("London to Tokyo time"). The live direction usually starts with the
  higher-ranked city, so without this 13 city pages (/time/tokyo/, /time/sydney/,
  /time/mumbai/ and others) would have lost every pair link. /time/toronto/,
  /time/hong-kong/ and /time/lahore/ have no live pair on either side.
- **No "Swap" button** on pair pages for now: optional in seo.md, left for later.
- The test databases (unit and e2e) now run `hold_pages` after wave 1, as production does.

### Fix 4: no Email share button

- **The planner's Email button is removed** (Asfand, 10 December 2026). In the server's HTML
  it was `href="mailto:"` until the script filled in the message; Cloudflare's Email Address
  Obfuscation rewrote that into a link to `/cdn-cgi/l/email-protection`, which does not
  exist on the site. Every planner page linked to it twice and Googlebot got 404.
- Removing only the address (the script would still set it) or turning off the Cloudflare
  setting would also have worked; Asfand chose a simpler share bar. Gmail, WhatsApp and
  "Copy times" remain for sending the times. The `email` link left `share.js` with it.
- A test checks that no live page or shared-slot page has `href="mailto:"` or an Email
  button. README's Cloudflare steps say to turn off the obfuscation if `CONTACT_EMAIL` is set.

### Fix 5: a site icon

- **The header logo as the icon** (`.mark`: night-blue rounded square, lilac and gold
  circles). Googlebot asked for `/favicon.ico` and got 404, and Google shows a site icon
  beside each result.
- **`favicon.ico` holds 48 x 48 and 32 x 32 PNG images** (Google asks for a multiple of
  48 px), and `favicon.svg` stays sharp at any size; `templates/base.html` links both.
  `scripts/favicon.py` (`make favicon`) draws them with the e2e image's Chromium and packs
  the .ico with the standard library: no new dependency.
- **Served by WhiteNoise from `static/root/`** (`WHITENOISE_ROOT`, new), at the site root.
  WhiteNoise's default cache time for these files (60 seconds) is kept: a longer one would
  need `WHITENOISE_MAX_AGE`, which changes every file that is not renamed by version. The
  Content Security Policy already allows images from the site itself.

### Fix 8: more links from city pages

- **Two new lists in each city page's "Compare" section**, at most 6 links each, live pages
  only, in priority order. /time/abu-dhabi/ and /time/seattle/ linked to only 7 indexable
  pages, no city page linked to a zone pair, and since fix 2 /time/toronto/,
  /time/hong-kong/ and /time/lahore/ had no pair links.
- **Cities with the same time** uses the clock comparison of fix 1 (`Clocks`), not zone
  names: /time/toronto/ links to /time/new-york/, /time/hong-kong/ to /time/singapore/.
- **Time zone converters: abbreviations whose main meaning (`ZoneAbbreviation.is_primary`)
  has the city's zone.** Not the abbreviation the city shows now: Manila's is "PST"
  (Philippine Standard Time) and Shanghai's "CST" (China Standard Time), which would link
  them to /pst-to-ist/ and /cst-to-ist/ (US Pacific and US Central time); and London shows
  BST in summer, so its GMT links would vanish half the year. Accepted limit: a city whose
  zone keeps the same time under another name (Toronto, Paris) gets no converter links.
  Shared meanings (AST, Arabia and Atlantic) are not counted; no AST page is live.

## Phone layout 3a: an app, not a smaller desktop page (13 December 2026)

Asfand's design "Phone Layout 3a (standalone).html" ("Ruler and frame v2"), for screens 600px
and narrower. The aim, in his words: on a phone the site should look like an Android or iPhone
app, not the full site shrunk down. Wider screens are unchanged. Agreed with Asfand on 12 and
13 December 2026, where the design and the site differed:

- **One page, two layouts.** The phone parts (the toolbar above the grid, the bottom bar, the
  share sheet, the header's icons and menu) are in the same HTML as the desktop ones, and the
  CSS shows one set or the other at 600px. The planner's logic is the same for both
  (`static/js/planner/main.js`); none of the design's sample data is used.
- **Header**: a slim bar that stays at the top, with the logo, a search icon and a menu icon.
  The page links, the city search and the light/dark switch move into the **menu sheet**,
  which slides up from the bottom (Asfand's choice over a side drawer). The footer stays.
- **Sheets** (`static/js/sheet.js`, site-wide): the menu, the share sheet and the city
  settings slide up from the bottom, with a handle; dragging it down 70px closes the sheet, as
  do a tap on the dimmed page, the × and Escape. They are `<dialog>` elements, so the focus
  stays inside. On wider screens the city settings stay a box in the middle, without the ×.
- **A small h1 stays** (19px) on the home page; the intro under it is hidden on phones, where
  "How to use the planner" below says the same. That how-to is a `<details>` that is open, and
  reads as a plain section, on wide screens, and starts closed on phones. Its third step now
  also says how to pick a slot on a phone. Pair pages keep their own h1 and answer.
- **One box for cities and typed times** ("Add a city, or type “3pm Dubai”"): text with a
  time offers one suggestion, "Convert …"; anything else searches cities. Wide screens keep the
  two boxes. Its text stays 16px, because iPhones zoom into smaller boxes.
- **Day pills**: two weeks in a row that scrolls sideways, each with its overlap, and the
  calendar button; no week arrows (Asfand). Wide screens still show one week with arrows, and
  "Better day in this week" still means the first seven days.
- **Toolbar above the grid**: the 12h/24h switch in front of the date (Asfand), then **Now**
  (today and the current hour, keeping the slot's length) and **Best · 3/5** (the first best
  window).
- **The Fit row is the ruler** (Asfand's choice over the design's ruler of home-city hours,
  which would repeat the home row): it stays at the top while the grid scrolls down, and a red
  bar marks the selected hours. The red frame and the now line are as on desktop.
- **Full city names, with Make home and Remove beside them** (Asfand): the name column is
  136px; a name takes up to two lines, then the city's time in the selected slot ("2 pm",
  "1 am Tue") and its gap to home. The row buttons (26px) are back on phones; they were hidden
  there when the column was 118px.
- **Hours are 38px wide** and a swipe stops on a whole hour; a fade on the right edge shows
  there are more, and goes once the grid is scrolled to the last hour (it half covered a slot
  selected there).
- **Choosing a slot**: a tap on an hour moves the slot there and keeps its length (on any touch
  screen: a drag scrolls the hours there, so only the mouse drags). The length is set with − and
  + in the bottom bar.
- **Bottom bar**: the slot ("Tue 8 Dec · 10 am – 1 pm"), the fit pill, the home city, − and +,
  and Share. It shows only while the grid is on screen (Asfand), so on pair pages it gets out of
  the way of the facts below, and it hides while a box has the keyboard.
- **Share sheet**: the meeting title and the calendar, send and copy buttons with short names
  ("Google", "Outlook work", "Apple (.ics)"). No Email (Fix 4). The Selected slot panel is
  hidden on phones: each city's time in the slot is under its name instead.
- **No clock changes** under the planner (as decided on 6 December), and **no web fonts**: the
  design's Inter is not loaded.
- **Two sets of controls are below the brief's 44px on phones, on purpose**, to fit the
  toolbar and the name column: Now, Best and the 12h/24h switch are 36px tall, and the row
  buttons 26px. Both meet WCAG 2.5.8's 24px (AA), and the row buttons repeat the city sheet's.
  The touch-target test runs at desktop width, where these are hidden.

## Wave 2 from an approved list (24 December 2026)

- **`data/wave2.csv` lists the 30 pages of wave 2** (Asfand). By priority alone the next 150
  included many near copies: US city pages in the same zone share about 98% of their text.
- **`release_wave` publishes `data/wave<n>.csv` when it exists**, in its order, and goes by
  priority when it does not. `--size` is refused for a listed wave, so it cannot publish other
  pages than the approved ones by accident.
- **From wave 2 on, a listed pair that repeats a live page is still passed over** (the reverse
  and same-zone twin rules).
- **Left out on purpose:** ET, PT and CT pairs (the EST/EDT pages and their like cover them),
  GMT to UTC (always the same time), and EDT, BST and CEST to IST, which are searched mostly
  while daylight saving time is on: consider them for March 2027.
- **The home page links to every live page, not only wave 1** (Asfand). Six of the ten new city
  pages (Denver, Phoenix, Calgary, Brisbane, Adelaide, Cairo) had no link from any other page,
  so Google would have found them through the sitemap alone.
