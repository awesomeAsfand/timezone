# Data sources

Where every dataset comes from and how it was built. Asfand approved all the tables on
4 December 2026. Each table
in `data/` is loaded by `python manage.py load_tables` (part of `make import-data`).

## 1. Cities: GeoNames

| | |
| --- | --- |
| Files | `countryInfo.txt`, `admin1CodesASCII.txt`, `cities15000.zip` from <https://download.geonames.org/export/dump/> |
| Licence | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), checked 4 December 2026. Credit GeoNames with a link; the site footer does this on every page, and About will too (Phase 4). |
| Imported | 252 countries, 3,865 regions, 34,258 cities (4 December 2026) |
| Code | `places/geonames.py`; downloads cached for a week in the `downloads` Docker volume |
| Re-run | Safe: rows are updated by GeoNames id. Cities that leave the file are kept, because a published page may use their slug. |

**Alternate names.** Search uses the Latin-script alternate names that `cities15000` already
carries (Bombay finds Mumbai, Cologne finds Köln), up to 40 per city. The separate
`alternateNamesV2.zip` (hundreds of MB) is not imported at launch.

**Sample.** `data/sample/` holds 150 of these cities, unchanged, for first runs and tests.

## 2. Time zone rules: tzdata

Python's `zoneinfo` with the `tzdata` package pinned in `requirements/base.txt` (2026.6 on
4 December 2026). Dependabot proposes updates weekly; each merge rebuilds and deploys.
Code: `zones/timemath.py`, tested against `tests/fixtures/time_cases.json` (hand-written
expected values; the planner's JavaScript passes the same file in the browser tests).
`PYTHONTZPATH` is empty in every image and in CI, so `zoneinfo` uses this package rather
than the operating system's zone files. The planner gets its offsets from the server through
`/api/zones/`, which reports the release in use (`2026f`).

Still to do (Asfand): subscribe the project's email address to the
[tz-announce](https://lists.iana.org/postorius/lists/tz-announce.iana.org/) mailing list.

## 3. Weekend days: `data/weekends.csv` (approved 4 December 2026)

No single authoritative dataset exists, so the table was built by hand on 4 December 2026:
one row per country (252), plus rows for regions that differ (5).

| Status | Rows | Meaning |
| --- | --- | --- |
| `verified` | 22 | Matches the cited source. Several sources are secondary (Wikipedia, holiday guides); spot-check them. |
| `default` | 226 | Saturday–Sunday, not checked one by one. Source: Wikipedia's "Workweek and weekend". |
| `needs_review` | 9 | Sources conflict or the rule changed recently. |

**Rows flagged as uncertain** (approved as they stand; recheck at each quarterly review):

| Place | Table says | Why it is flagged |
| --- | --- | --- |
| Iran | Friday | Friday is the only official day; many offices also close Thursday. Parliament voted in 2024 for Friday–Saturday, then Thursday; no final approval found. `thu,fri` may suit a planner better. |
| Afghanistan | Friday–Saturday | Current holiday calendars say Friday–Saturday; older sources say Thursday–Friday. |
| Nepal | Saturday–Sunday | Government offices since 6 April 2026 (was Saturday only), tied to fuel shortages; private offices often close Saturday only. May be reversed. |
| Sharjah (UAE region) | Friday–Sunday | Government sector only; private businesses mostly follow the UAE's Saturday–Sunday. |
| Sudan | Friday–Saturday | Sources conflict. |
| Somalia | Friday | Some sources say Thursday–Friday. |
| Djibouti | Friday | Some sources say Friday–Saturday. |
| Mauritania | Saturday–Sunday | A 2014 change is reported; some sources still say Friday–Saturday. |
| Palestinian Territory | Friday–Saturday | Some businesses close Friday and Sunday. |

Other notable rows: Saudi Arabia, Qatar, Kuwait, Bahrain, Oman, Egypt, Jordan, Iraq, Algeria,
Libya, Yemen, Syria, Bangladesh and the Maldives are Friday–Saturday; Israel is
Friday–Saturday (mixed practice noted); Brunei is Friday and Sunday; the UAE is
Saturday–Sunday; Malaysia is Saturday–Sunday except Kedah, Kelantan and Terengganu
(Friday–Saturday), and Johor returned to Saturday–Sunday on 1 January 2025.

Sources used: the [UAE government portal](https://u.ae/en/information-and-services/jobs/Sector-of-employment/working-in-uae-government-sector/working-hours-in-the-public-sector),
[Nepal Press, 5 April 2026](https://english.nepalpress.com/2026/04/05/government-decides-to-give-weekly-holiday-on-saturday-and-sunday/),
[The Washington Institute on Iran's weekend debate](https://www.washingtoninstitute.org/policy-analysis/irans-debate-about-weekends-highlights-tehrans-ideological-constraints),
[Expat Guide on Malaysian states](https://expat.guide/kuala-lumpur/weekend-changes-by-state),
[StatHolidays on Friday–Saturday countries](https://statholidays.com/blog/friday-saturday-weekend-countries/),
[Wikipedia, Workweek and weekend](https://en.wikipedia.org/wiki/Workweek_and_weekend), and
the other links in the file's `source_url` column.

Review every quarter; log each check in `docs/data-log.md`.

## 4. Zone abbreviations: `data/abbreviations.csv` and `data/abbreviation_pairs.csv` (approved 4 December 2026)

73 meanings of 64 abbreviations. Every offset is checked against tzdata when the file loads,
so a wrong offset stops the load. Ambiguous abbreviations have one **primary** meaning,
used on their pair pages; the others go in a disambiguation block. AST has no primary: both meanings are **shared**, so its pages show
both conversions side by side. Every ambiguous meaning is labelled the same way on pages:
"IST (UTC+5:30) – India", "AST (UTC−4) – Atlantic".


| Abbreviation | Primary | Also |
| --- | --- | --- |
| IST | India Standard Time (+5:30) | Irish Standard Time (+1), Israel Standard Time (+2) |
| CST | Central Standard Time (−6) | China Standard Time (+8), Cuba Standard Time (−5) |
| CDT | Central Daylight Time (−5) | Cuba Daylight Time (−4) |
| BST | British Summer Time (+1) | Bangladesh Standard Time (+6) |
| PST | Pacific Standard Time (−8) | Philippine Standard Time (+8) |
| GST | Gulf Standard Time (+4) | South Georgia Time (−2) |
| AST | *None: both shared* | AST (UTC−4) – Atlantic and AST (UTC+3) – Arabia, shown side by side |

The pairs file lists 102 pairs in both directions (204 pages), ranked by estimated demand
around the India–US, US-internal, US–UK/Europe, US–Asia-Pacific and Gulf–South Asia
corridors. Replace the ranks with Keyword Planner volumes when available. Added at Asfand's request
on 4 December 2026: AST–IST and AST–PKT in both directions (Saudi Arabia and the Gulf to
India and Pakistan), shown with both AST meanings.

## 5. Top cities: `data/top_cities.csv` (approved 4 December 2026)

300 cities get city pages; the first 100 (with a `pair_rank`) also get city-pair pages
(100 × 99 = 9,900).

**Why not population order.** By population alone, about 50 of the top 120 are Chinese cities,
which all share one time zone: their pages would be near-identical, the pattern Google's
scaled-content policy targets. Population also ranks city districts (Pudong, Puxi) and misses
business hubs (San Francisco has 0.8 million people; Zurich 0.4 million).

**How it was built.** By hand, in this order of priority:
1. **Business corridors** the brief names: US, UK, Europe, Gulf, South Asia, then East and
   South-East Asia, Australia, Canada, Latin America and Africa.
2. **Time-zone coverage**: at least one city in every distinct US/Canadian zone (Phoenix,
   Honolulu, Anchorage, St. John's), half- and quarter-hour zones (Adelaide, Tehran,
   Kathmandu, Kabul, Yangon), and zones without daylight saving.
3. **Capitals** with international demand.
4. **Population** as a tie-break, and to fill the remaining places.

Each row's `reason` column says which rule put it there. GeoNames ids were resolved from
names and checked by hand (region given where names clash).

**Preferred slugs** (column `slug`) replace awkward GeoNames names: `new-york` (New York City),
`washington-dc`, `frankfurt` (Frankfurt am Main), `cologne` (Köln), `seville` (Sevilla),
`mecca` (Makkah), `medina` (Madinah), `ulaanbaatar` (Ulan Bator), `naypyidaw`. Pages will
show GeoNames' names unless a display-name column is added in Phase 4; say if you want one.

**Short codes** (for slot links like `?c=khi,lon,nyc`) are left empty for now; Phase 5 will
propose them. Until then slot links can use slugs.

## 6. Wave 1: `data/wave1.csv` (approved 4 December 2026)

148 pages: 8 static, the top 40 city pages, 35 city pairs in both directions (70 pages) and
15 zone pairs in both directions (30 pages). Every city in a wave-1 pair also has its
city page in wave 1, so internal links stay inside published pages. Ranked by corridors;
the `volume` column is empty because the draft list with Keyword Planner volumes was not in
the project folder. Send it and I will re-rank.

## 7. Wave 2: `data/wave2.csv` (approved 24 December 2026)

30 pages: 10 city pages, 14 city pairs and 6 zone pairs, chosen by search volume (Google
Keyword Planner, worldwide, December 2025 to November 2026) from the pages that share under
90% of their text with every live page of their type and with each other. The `volume` column
is Keyword Planner's range for the page's most-searched keyword.
