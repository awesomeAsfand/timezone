"""City search: accent-insensitive, typo-tolerant, biggest places first.

Stored search text is folded in Python (places.text.fold) and indexed with pg_trgm. The
query is folded the same way, so "sao paulo", "São Paulo" and "Sao Pualo" all match.
PostgreSQL's unaccent() is not used, because it cannot back an index directly.
"""

import hashlib
import math
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.contrib.postgres.search import TrigramWordSimilarity
from django.core.cache import cache
from django.db import connection, transaction
from django.db.models import F, Q
from django.utils import timezone

from .models import City
from .text import fold, normalize_query
from .weekends import weekend_from_rules, weekend_rules

MIN_QUERY_LENGTH = 2
MAX_QUERY_LENGTH = 80
DEFAULT_LIMIT = 10
MAX_LIMIT = 25
CACHE_SECONDS = 24 * 3600
VERSION_KEY = "city-search-version"

# Ranking. Tuned on the full GeoNames import; see tests/test_search_api.py.
SIMILARITY_THRESHOLD = 0.5  # pg_trgm's default is 0.6
FUZZY_MIN_LENGTH = 4
PREFIX_CANDIDATES = 30
FUZZY_CANDIDATES = 60
POPULATION_WEIGHT = 0.2  # per factor of 10 in population
EXACT_BONUS = 0.3
PREFIX_BONUS = 0.15
TOP_CITY_BONUS = 0.25
QUALIFIER_BONUS = 0.6
# Short alternate names ("nyc", "la", "kl") are matched whole and count like an exact name.
# Longer ones are left to the fuzzy step: as a bonus they would put Qarshi, whose alternate
# names include "Karchi", above Karachi.
ALIAS_MAX_LENGTH = 3

# The UTC row of the planner. Not a city: no page, Saturday-Sunday weekend.
UTC_SLUG = "utc"
UTC_PAYLOAD = {
    "id": 0,
    "slug": UTC_SLUG,
    "name": "UTC",
    "region": "",
    "country": "Coordinated Universal Time",
    "country_code": "",
    "timezone": "Etc/UTC",
    "population": 0,
    "lat": None,
    "lon": None,
    "weekend": [6, 7],
}


def search_version() -> str:
    """Part of every cached search, lookup and table key: the data version (bumped by each
    import) and the release, so a deploy never serves results built by older code."""
    return f"{settings.RELEASE}.{cache.get_or_set(VERSION_KEY, 1, timeout=None)}"


def bump_search_version() -> None:
    """Invalidate cached search results (called after every import)."""
    try:
        cache.incr(VERSION_KEY)
    except ValueError:
        cache.set(VERSION_KEY, 2, timeout=None)


def _score(city: City, q: str) -> float:
    """Text similarity, plus size (a bigger place is the likelier meaning), plus a small
    bonus when the name itself is typed exactly or started. "karchi" finds Karachi before
    Qarshi, whose alternate names include "Karchi"; "sidney" finds Sydney, Australia first."""
    name = normalize_query(city.ascii_name)  # "Frankfurt (Oder)" -> "frankfurt oder"
    bonus = 0.0
    if name == q:
        bonus = EXACT_BONUS
    elif q.startswith(name + " "):
        # "paris texas": the words after the name say which Paris. They count only if they
        # really are the region or country, so "santiago de compostela" stays in Spain.
        qualifier = q[len(name) + 1 :]
        places = [normalize_query(city.country.name)]
        if city.region_id:
            places.append(normalize_query(city.region.ascii_name))
        if any(place.startswith(qualifier) for place in places):
            bonus = EXACT_BONUS + QUALIFIER_BONUS
    elif name.startswith(q):
        bonus = PREFIX_BONUS
    elif len(q) <= ALIAS_MAX_LENGTH and _is_alias(city, q):
        bonus = EXACT_BONUS  # a whole alternate name: "nyc" is New York City
    if city.page_rank is not None:  # hand-picked in data/top_cities.csv
        bonus += TOP_CITY_BONUS
    return city.similarity + POPULATION_WEIGHT * math.log10(city.population + 1) + bonus


def _is_alias(city: City, q: str) -> bool:
    """Whether q is one of the city's alternate names (not its region or country)."""
    if q not in city.search_text.split(" | "):
        return False
    others = {fold(city.country.name)}
    if city.region_id:
        others.update({fold(city.region.name), fold(city.region.ascii_name)})
    return q not in others


def search_cities(query: str, limit: int = DEFAULT_LIMIT) -> list[City]:
    q = normalize_query(query)[:MAX_QUERY_LENGTH]
    if len(q) < MIN_QUERY_LENGTH:
        return []
    limit = max(1, min(limit, MAX_LIMIT))

    # 1. Names that start with the query, biggest first (handles "lo", "san").
    candidates = set(
        City.objects.filter(ascii_name__istartswith=q)
        .order_by("-population")
        .values_list("pk", flat=True)[:PREFIX_CANDIDATES]
    )
    # 3. Fuzzy matches on every stored name, through the trigram index. The threshold is
    #    lowered for this query only, so two-word typos ("new yrok") still match. Queries
    #    under four letters are still being typed: prefixes serve them better, and faster.
    # 2. Short alternate names typed whole ("nyc", "la"), through the same trigram index.
    if len(q) <= ALIAS_MAX_LENGTH:
        candidates.update(
            City.objects.filter(
                Q(search_text__contains=f"| {q} |") | Q(search_text__endswith=f"| {q}")
            )
            .order_by("-population")
            .values_list("pk", flat=True)[:PREFIX_CANDIDATES]
        )
    if len(q) >= FUZZY_MIN_LENGTH:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "SET LOCAL pg_trgm.word_similarity_threshold = %s", [SIMILARITY_THRESHOLD]
            )
            candidates.update(
                City.objects.filter(search_text__trigram_word_similar=q)
                .annotate(similarity=TrigramWordSimilarity(q, "search_text"))
                # Ties (every town in New York State matches "new york") go to the biggest.
                .order_by("-similarity", "-population")
                .values_list("pk", flat=True)[:FUZZY_CANDIDATES]
            )
    if not candidates:
        return []

    cities = (
        City.objects.filter(pk__in=candidates)
        .select_related("country", "region")
        .annotate(similarity=TrigramWordSimilarity(q, "search_text"))
    )
    return sorted(cities, key=lambda c: (-_score(c, q), -c.population))[:limit]


def city_payload(city: City, rules: dict | None = None) -> dict:
    rules = weekend_rules() if rules is None else rules
    return {
        "id": city.geonameid,
        "slug": city.slug,
        "name": city.name,
        "region": city.display_region,
        "country": city.country.name,
        "country_code": city.country_id,
        "timezone": city.timezone,
        "population": city.population,
        "lat": float(city.latitude),
        "lon": float(city.longitude),
        "weekend": list(weekend_from_rules(rules, city.country_id, city.region_id)),
    }


def _zone_city(tz: str) -> City | None:
    """The city that stands for a zone: its highest-ranked top city, else its biggest."""
    return (
        City.objects.filter(timezone=tz)
        .select_related("country", "region")
        .order_by(F("page_rank").asc(nulls_last=True), "-population")
        .first()
    )


def abbreviation_hits(query: str) -> list[dict]:
    """A typed zone abbreviation ("pst", "gmt", "ist"): the zone itself as a row (PST, a
    fixed UTC−8), then the city that stands for it, labelled with whether it keeps that
    offset all year. An abbreviation with one primary meaning gives that meaning; a shared
    one (AST) gives all."""
    from zones import timemath
    from zones.models import ZoneAbbreviation
    from zones.rows import rows_for

    q = normalize_query(query).replace(" ", "")
    if not 2 <= len(q) <= 5:
        return []
    meanings = list(ZoneAbbreviation.objects.filter(slug=q).order_by("utc_offset_minutes"))
    primary = [m for m in meanings if m.is_primary]
    meanings = primary or [m for m in meanings if m.is_shared]
    if not meanings:
        return []
    if meanings[0].zone == UTC_PAYLOAD["timezone"]:
        return [{**UTC_PAYLOAD, "via": meanings[0].label}]

    rules = weekend_rules()
    hits = list(rows_for(q))
    now = timezone.now()
    for meaning in meanings:
        city = _zone_city(meaning.zone)
        if city is None:
            continue
        if meaning.kind == "generic":
            via = f"City · on {meaning.abbr} ({meaning.name})"
        else:
            steady = not timemath.transitions_between(meaning.zone, now, now + timedelta(days=366))
            when = "all year" if steady else "part of the year"
            via = f"City · on {meaning.abbr} ({meaning.utc_label}) {when}"
        hits.append({**city_payload(city, rules), "via": via})
    return hits


def cached_search(query: str, limit: int = DEFAULT_LIMIT) -> list[dict]:
    folded = normalize_query(query)[:MAX_QUERY_LENGTH]
    digest = hashlib.sha256(folded.encode()).hexdigest()[:32]
    key = f"city-search:{search_version()}:{limit}:{digest}"
    results = cache.get(key)
    if results is None:
        hits = abbreviation_hits(query)
        rules = weekend_rules()
        seen = {hit["id"] for hit in hits}
        results = hits + [
            city_payload(c, rules) for c in search_cities(query, limit) if c.geonameid not in seen
        ]
        results = results[:limit]
        cache.set(key, results, CACHE_SECONDS)
    return results


MAX_LOOKUP = 12


def cities_by_slug(slugs: list[str]) -> list[dict]:
    """Payloads for the given slugs, in the given order; unknown slugs are left out."""
    slugs = list(dict.fromkeys(slugs))[:MAX_LOOKUP]
    rules = weekend_rules()
    found = {
        c.slug: city_payload(c, rules)
        for c in City.objects.filter(slug__in=slugs).select_related("country", "region")
    }
    found[UTC_SLUG] = UTC_PAYLOAD
    if any(s.startswith("tz-") for s in slugs):
        from zones.rows import zone_rows

        found |= zone_rows()
    return [found[s] for s in slugs if s in found]


def city_for_timezone(tz: str) -> dict | None:
    """The city to start the planner from for a visitor's time zone.

    A browser can report an old name for a zone ("Asia/Calcutta", "Europe/Kiev") that no
    city uses. Then the top city with the same offsets in January and July stands in."""
    from zones import timemath

    if tz in ("UTC", "Etc/UTC", "Etc/GMT"):
        return UTC_PAYLOAD
    if tz not in timemath.zone_names():
        return None
    key = f"tz-city:{search_version()}:{tz}"
    payload = cache.get(key)
    if payload is None:
        city = _zone_city(tz)
        if city is None:
            year = timezone.now().year
            probes = [datetime(year, 1, 15, tzinfo=UTC), datetime(year, 7, 15, tzinfo=UTC)]
            want = [timemath.offset_minutes(tz, t) for t in probes]
            tops = (
                City.objects.filter(page_rank__isnull=False)
                .select_related("country", "region")
                .order_by("page_rank")
            )
            city = next(
                (
                    c
                    for c in tops
                    if [timemath.offset_minutes(c.timezone, t) for t in probes] == want
                ),
                None,
            )
        payload = city_payload(city) if city else {}
        cache.set(key, payload, CACHE_SECONDS)
    return payload or None
