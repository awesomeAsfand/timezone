"""Phase 5 pages: slot links (/meeting/), calendar files (/ics/), the clock widget's page
(/widget/) and the widget itself (/embed/clock/)."""

import re

from django.conf import settings
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import render
from django.template.loader import render_to_string
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.http import require_safe

from places.models import City

from . import facts, share
from .cache import cached_html
from .planner import planner_context
from .seo import Seo
from .views import _clock_data, _serve, _static_find, _static_seo, now

# ------------------------------------------------------------------ slot links


@require_safe
def meeting(request):
    """A shared slot: noindex, canonical to the planner, every city's time in the HTML."""
    seo = Seo(
        "Meeting time in every city",
        "A meeting time shared from the meeting planner, in each person's local time.",
        "/meeting-planner/",
        indexable=False,
        breadcrumbs=[("Meeting planner", "/meeting-planner/")],
    )
    try:
        slot = share.parse_slot_link(request.GET)
    except share.BadSlot as exc:
        response = render(
            request, "pages/meeting.html", {"seo": seo, "error": str(exc)}, status=400
        )
    else:
        start = slot.start
        context = {
            "seo": seo,
            "slot": slot,
            "utc_start": f"{start:%H:%M} UTC on {start:%A} {start.day} {start:%B %Y}",
            "length": facts.duration(slot.minutes),
            **planner_context([c.slug for c in slot.cities]),
            "planner_slot": {
                "start": int(start.timestamp() * 1000),
                "minutes": slot.minutes,
            },
        }
        response = render(request, "pages/meeting.html", context)
    response["X-Robots-Tag"] = "noindex"
    return response


@require_safe
def ics_file(request):
    """A calendar file for one slot. Nothing is stored; the address holds everything."""
    try:
        slot = share.parse_ics_request(request.GET)
    except share.BadSlot as exc:
        response = HttpResponseBadRequest(str(exc), content_type="text/plain; charset=utf-8")
    else:
        response = HttpResponse(share.ics(slot), content_type="text/calendar; charset=utf-8")
        name = re.sub(r"[^a-z0-9]+", "-", slot.title.lower()).strip("-") or "meeting"
        response["Content-Disposition"] = f'attachment; filename="{name[:40]}.ics"'
        response["Cache-Control"] = "private, max-age=0"
    response["X-Robots-Tag"] = "noindex"
    return response


# ---------------------------------------------------------------------- widget

EMBED_MAX = 6
EMBED_DEFAULT = ["london", "new-york", "tokyo"]
FORMATS = {"12", "24"}
THEMES = {"auto", "light", "dark"}
ROW_PX = 44
FRAME_PX = 56  # padding and the "Powered by" line


def embed_height(n: int) -> int:
    return FRAME_PX + ROW_PX * n


def embed_options(params) -> tuple[list[City], str, str]:
    """Cities, clock format and theme from the query string. No c= gives the defaults;
    a c= naming no known city gives none."""
    raw = params.get("c")
    cities = share.parse_cities(raw if raw is not None else ",".join(EMBED_DEFAULT))
    fmt = params.get("fmt", "12")
    theme = params.get("theme", "auto")
    return cities[:EMBED_MAX], fmt if fmt in FORMATS else "12", theme if theme in THEMES else "auto"


def embed_query(cities, fmt: str, theme: str) -> str:
    return f"c={','.join(c.slug for c in cities)}&fmt={fmt}&theme={theme}"


def embed_code(cities, fmt: str, theme: str) -> str:
    src = f"https://{settings.SITE_DOMAIN}/embed/clock/?{embed_query(cities, fmt, theme)}"
    return (
        f'<iframe src="{src}" title="World clock" width="320" '
        f'height="{embed_height(len(cities))}" style="border:0" loading="lazy"></iframe>'
    )


@require_safe
@xframe_options_exempt
def embed_clock(request):
    """The widget other sites frame. No analytics, no cookies, no consent banner."""
    cities, fmt, theme = embed_options(request.GET)
    if not cities:
        raise Http404("No city this site knows.")
    query = embed_query(cities, fmt, theme)

    def build():
        t = now()
        clocks = [{"city": c, **_clock_data(c.timezone, t)} for c in cities]
        context = {
            "clocks": clocks,
            "fmt": fmt,
            "theme": theme,
            "SITE_NAME": settings.SITE_NAME,
            "home": f"https://{settings.SITE_DOMAIN}/",
        }
        html = render_to_string("embed/clock.html", context)
        return html, facts.expires_at([c.timezone for c in cities], t)

    response = HttpResponse(cached_html(f"/embed/clock/?{query}", build))
    # Only /embed/ may be framed, by any site.
    response["Content-Security-Policy"] = "frame-ancestors *"
    response["X-Robots-Tag"] = "noindex"
    response["Cache-Control"] = "public, max-age=300"
    return response


def widget(request):
    page, preview = _static_find(request, "widget")

    def build():
        cities, fmt, theme = embed_options({})
        seo = _static_seo(
            page,
            preview,
            "Free world clock widget for your website",
            "Show live clocks for up to six cities on your site: pick the cities, 12 or "
            "24-hour time and a light, dark or automatic theme, then copy one line of code.",
            image="page",
            qa=WIDGET_QA,
        )
        context = {
            "seo": seo,
            "cities": cities,
            "fmt": fmt,
            "theme": theme,
            "query": embed_query(cities, fmt, theme),
            "height": embed_height(len(cities)),
            "code": embed_code(cities, fmt, theme),
            "max": EMBED_MAX,
            "qa": WIDGET_QA,
        }
        return "pages/widget.html", context, None

    return _serve(request, page, preview, build)


WIDGET_QA = [
    facts.QA(
        "How do I add the world clock to my website?",
        "Choose up to six cities, the clock format and a theme on this page, copy the code "
        "and paste it into your page's HTML where the clock should appear.",
    ),
    facts.QA(
        "Does the widget change for daylight saving time?",
        "Yes. Each clock carries its city's next clock change from the IANA time zone "
        "database and switches at that moment, even if the page stays open.",
    ),
    facts.QA(
        "Does the widget set cookies or track visitors?",
        "No. The widget sets no cookies and loads no analytics.",
    ),
    facts.QA(
        "How many cities can the widget show?",
        f"Up to {EMBED_MAX} cities, in the order you add them.",
    ),
]
