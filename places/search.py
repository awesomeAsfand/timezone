"""City search: accent-insensitive, typo-tolerant, biggest places first.

Stored search text is folded in Python (places.text.fold) and indexed with pg_trgm. The
query is folded the same way, so "sao paulo", "São Paulo" and "Sao Pualo" all match.
PostgreSQL's unaccent() is not used, because it cannot back an index directly.
"""

import hashlib
import math

from django.contrib.postgres.search import TrigramWordSimilarity
from django.core.cache import cache
from django.db import connection, transaction

from .models import City
from .text import normalize_query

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


def search_version() -> int:
    return cache.get_or_set(VERSION_KEY, 1, timeout=None)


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
    if city.page_rank is not None:  # hand-picked in data/top_cities.csv
        bonus += TOP_CITY_BONUS
    return city.similarity + POPULATION_WEIGHT * math.log10(city.population + 1) + bonus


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
    # 2. Fuzzy matches on every stored name, through the trigram index. The threshold is
    #    lowered for this query only, so two-word typos ("new yrok") still match. Queries
    #    under four letters are still being typed: prefixes serve them better, and faster.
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


def city_payload(city: City) -> dict:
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
    }


def cached_search(query: str, limit: int = DEFAULT_LIMIT) -> list[dict]:
    folded = normalize_query(query)[:MAX_QUERY_LENGTH]
    digest = hashlib.sha256(folded.encode()).hexdigest()[:32]
    key = f"city-search:{search_version()}:{limit}:{digest}"
    results = cache.get(key)
    if results is None:
        results = [city_payload(c) for c in search_cities(query, limit)]
        cache.set(key, results, CACHE_SECONDS)
    return results
