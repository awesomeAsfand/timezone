import re

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from core.ratelimit import rate_limit

from .search import DEFAULT_LIMIT, MAX_LIMIT, MAX_LOOKUP, cached_search, cities_by_slug
from .search import city_for_timezone as find_city_for_timezone

SLUG_RE = re.compile(r"^[a-z0-9-]{1,100}$")


def _api_response(data: dict, max_age: int = 3600) -> JsonResponse:
    response = JsonResponse(data)
    response["Cache-Control"] = f"public, max-age={max_age}"
    response["X-Robots-Tag"] = "noindex"
    return response


@require_GET
@rate_limit("city-search", per_minute=settings.SEARCH_RATE_LIMIT_PER_MINUTE)
def city_search(request):
    """GET /api/cities/?q=karachi&limit=10 -> {"results": [...]}. Never indexed."""
    query = request.GET.get("q", "")
    try:
        limit = int(request.GET.get("limit", DEFAULT_LIMIT))
    except ValueError:
        limit = DEFAULT_LIMIT
    limit = max(1, min(limit, MAX_LIMIT))
    return _api_response({"query": query, "results": cached_search(query, limit)})


@require_GET
@rate_limit("city-search", per_minute=settings.SEARCH_RATE_LIMIT_PER_MINUTE)
def city_lookup(request):
    """GET /api/cities/lookup/?slugs=london,new-york&tz=Asia/Karachi

    -> {"results": [cities for the slugs, in order], "tz_city": city for the zone or null}.
    The planner uses it to restore a saved or linked list, and to pick a visitor's home city.
    """
    slugs = [s for s in request.GET.get("slugs", "").split(",") if SLUG_RE.match(s)]
    tz = request.GET.get("tz", "")[:64]
    return _api_response(
        {
            "results": cities_by_slug(slugs[:MAX_LOOKUP]),
            "tz_city": find_city_for_timezone(tz) if tz else None,
        }
    )
