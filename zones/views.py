from datetime import UTC, date, datetime, timedelta

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from core.ratelimit import rate_limit

from . import timemath

MAX_ZONES = 24
MAX_SPAN_DAYS = 800
MIN_YEAR, MAX_YEAR = 1970, 2100


def _bad(message: str) -> JsonResponse:
    response = JsonResponse({"error": message}, status=400)
    response["X-Robots-Tag"] = "noindex"
    return response


def _ms(instant: datetime) -> int:
    return int(instant.timestamp() * 1000)


@require_GET
@rate_limit("zones", per_minute=settings.SEARCH_RATE_LIMIT_PER_MINUTE)
def zone_data(request):
    """GET /api/zones/?tz=Asia/Karachi,Europe/London&from=2026-12-01&to=2027-12-31

    Each zone's UTC offset at `from` (00:00 UTC) and every clock change up to `to` (00:00
    UTC, exclusive), computed with zoneinfo and the pinned tzdata. The planner draws from
    this rather than trusting the browser's own (possibly outdated) time zone rules, and
    falls back to the browser only when this request fails.
    """
    names = list(dict.fromkeys(t for t in request.GET.get("tz", "").split(",") if t))
    if not names:
        return _bad("Give one or more zones: ?tz=Asia/Karachi,Europe/London")
    if len(names) > MAX_ZONES:
        return _bad(f"At most {MAX_ZONES} zones per request.")
    unknown = [n for n in names if n not in timemath.zone_names()]
    if unknown:
        return _bad(f"Unknown time zone: {unknown[0][:64]}")
    try:
        start = date.fromisoformat(request.GET.get("from", ""))
        end = date.fromisoformat(request.GET.get("to", ""))
    except ValueError:
        return _bad("Give from and to as dates: from=2026-12-01&to=2027-12-31")
    if not (start < end and (end - start) <= timedelta(days=MAX_SPAN_DAYS)):
        return _bad(f"to must be after from, and at most {MAX_SPAN_DAYS} days later.")
    if start.year < MIN_YEAR or end.year > MAX_YEAR:
        return _bad(f"Dates must be between {MIN_YEAR} and {MAX_YEAR}.")

    t0 = datetime(start.year, start.month, start.day, tzinfo=UTC)
    t1 = datetime(end.year, end.month, end.day, tzinfo=UTC)
    zones = {}
    for name in names:
        zones[name] = {
            "offset": timemath.offset_minutes(name, t0),
            "transitions": [
                {
                    "t": _ms(tr.instant),
                    "at": tr.instant.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "before": tr.offset_before,
                    "after": tr.offset_after,
                }
                for tr in timemath.transitions_between(name, t0, t1)
            ],
        }
    response = JsonResponse(
        {
            "tzdata": timemath.tzdata_version(),
            "from": _ms(t0),
            "to": _ms(t1),
            "zones": zones,
        }
    )
    # Rules change only when a new tzdata release is deployed.
    response["Cache-Control"] = "public, max-age=86400"
    response["X-Robots-Tag"] = "noindex"
    return response
