from django.shortcuts import render

from places.search import cities_by_slug

# Cities the planner adds after the visitor's own, skipping any in the same time zone, up to
# five rows. A UI default, not data: the busiest corridors in the brief (UK, US, Gulf, Asia).
PLANNER_DEFAULTS = ["london", "new-york", "dubai", "singapore", "tokyo", "sydney"]


def planner_context(preload: list[str] | None = None) -> dict:
    """What a page needs to show the planner: payloads for the default cities (so the first
    draw needs no search request) and, for pair pages, the cities to preload."""
    preload = preload or []
    return {
        "planner_seed": cities_by_slug(list(dict.fromkeys(preload + PLANNER_DEFAULTS))),
        "planner_defaults": PLANNER_DEFAULTS,
        "planner_preload": preload,
    }


def home(request):
    return render(request, "core/home.html", planner_context())


def meeting_planner(request):
    return render(request, "core/meeting_planner.html", planner_context())
