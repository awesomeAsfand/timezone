from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from core.ratelimit import rate_limit

from .search import DEFAULT_LIMIT, MAX_LIMIT, cached_search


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

    response = JsonResponse({"query": query, "results": cached_search(query, limit)})
    response["Cache-Control"] = "public, max-age=3600"
    response["X-Robots-Tag"] = "noindex"
    return response
