"""Every page a visitor or crawler can open, apart from the APIs and the health check."""

from datetime import UTC, datetime

from django.conf import settings
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, HttpResponsePermanentRedirect
from django.shortcuts import render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.http import require_GET

from places.models import City, WeekendRule
from places.search import cached_search
from zones import timemath
from zones.models import ZoneAbbreviation

from . import facts
from .cache import cached_html
from .models import Page
from .planner import planner_context
from .publishing import Clocks
from .registry import STATIC_PAGES
from .seo import Seo, absolute

SITEMAP_LIMIT = 50000
SITEMAP_TYPES = {
    "static": Page.STATIC,
    "cities": Page.CITY,
    "city-pairs": Page.CITY_PAIR,
    "zone-pairs": Page.ZONE_PAIR,
}


def now() -> datetime:
    return timezone.now().astimezone(UTC)


def _html(request, html: str) -> HttpResponse:
    response = HttpResponse(html)
    response["Cache-Control"] = "public, max-age=300"
    return response


def _find(request, path: str) -> tuple[Page, bool]:
    """The page at a path, and whether this is a staff preview of an unpublished page.
    Unpublished pages are 404 for everyone else."""
    page = (
        Page.objects.select_related(
            "city__country", "city__region", "city_b__country", "city_b__region", "zone_pair"
        )
        .filter(path=path)
        .first()
    )
    if page is None:
        raise Http404
    if page.is_live:
        return page, False
    if request.user.is_authenticated and request.user.is_staff:
        return page, True
    raise Http404


def _live(**filters):
    return Page.objects.live().filter(**filters)


def _static_find(request, key: str) -> tuple[Page, bool]:
    """Like _find, for a static page. The home page is always served."""
    page = Page.objects.filter(kind=Page.STATIC, key=key).first()
    if key == "home" and (page is None or not page.published):
        return page or Page(kind=Page.STATIC, key=key, path="/"), False
    if page is None:
        raise Http404
    return _find(request, page.path)


def _serve(request, page: Page, preview: bool, build):
    """build() -> (template, context, expires). Cached unless previewing."""

    def render_page():
        template, context, expires = build()
        context["preview"] = preview
        return render_to_string(template, context, request), expires

    if preview:
        html, _ = render_page()
        return HttpResponse(html)
    return _html(request, cached_html(page.path, render_page))


# --------------------------------------------------------------------- city pages


def city_page(request, slug):
    page, preview = _find(request, f"/time/{slug}/")

    def build():
        t = now()
        city = page.city
        f = facts.city_facts(city, t)
        zones = [city.timezone] + [h.timezone for h, _ in f.hub_overlaps]
        # Either side: one direction of each pair is live, often the one starting elsewhere.
        pairs = list(
            _live(kind=Page.CITY_PAIR)
            .filter(Q(city=city) | Q(city_b=city))
            .select_related("city", "city_b")
            .order_by("priority")[:10]
        )
        same_time = _same_time_cities(city, t)
        converters = _zone_pairs_for(city)
        seo = Seo(
            f.title,
            f.description,
            page.path,
            indexable=not preview,
            image="city",
            updated=facts.updated_on(zones, t, page.published_at),
            breadcrumbs=[(f"Time in {city.name}", page.path)],
            qa=f.qa,
        )
        context = {
            "seo": seo,
            "f": f,
            "page": page,
            "pairs": pairs,
            "same_time": same_time,
            "converters": converters,
            "clock": {"tz": city.timezone, **_clock_data(city.timezone, t)},
            "fmt_date": facts.fmt_date,
        }
        return "pages/city.html", context, facts.expires_at(zones, t, city.timezone)

    return _serve(request, page, preview, build)


CITY_LINKS = 6  # at most, of each kind below


def _same_time_cities(city: City, t: datetime) -> list[Page]:
    """Other live city pages whose zone keeps the same time as this city's over the next
    12 months, whatever its name: /time/toronto/ -> /time/new-york/."""
    clocks = Clocks(t)
    others = _live(kind=Page.CITY).exclude(city=city).select_related("city").order_by("priority")
    return [p for p in others if clocks.keeps_same_time(city.timezone, p.city.timezone)][
        :CITY_LINKS
    ]


def _zone_pairs_for(city: City) -> list[Page]:
    """Live zone-pair pages for an abbreviation whose main meaning is the city's zone:
    /time/new-york/ -> /est-to-ist/. Not the abbreviation the city shows now: Manila's "PST"
    is Philippine time, not the Pacific time of /pst-to-ist/, and London is BST in summer."""
    slugs = list(
        ZoneAbbreviation.objects.filter(is_primary=True, zone=city.timezone).values_list(
            "slug", flat=True
        )
    )
    if not slugs:
        return []
    return list(
        _live(kind=Page.ZONE_PAIR)
        .filter(Q(zone_pair__from_slug__in=slugs) | Q(zone_pair__to_slug__in=slugs))
        .select_related("zone_pair")
        .order_by("priority")[:CITY_LINKS]
    )


def _clock_data(tz: str, t: datetime) -> dict:
    """What the live clock script needs: the offset now and at the next clock change."""
    nxt = timemath.next_transition(tz, t, horizon_days=400)
    return {
        "offset": timemath.offset_minutes(tz, t),
        "change_at": int(nxt.instant.timestamp() * 1000) if nxt else "",
        "offset_after": nxt.offset_after if nxt else "",
    }


# ---------------------------------------------------------------- pair pages


def pair_page(request, a, b):
    try:
        page, preview = _find(request, f"/{a}-to-{b}/")
    except Http404:
        # One direction of each pair stays (pages/publishing.py); the other moved there for
        # good. Staff still preview the held page itself (_find returns it to them).
        mirror = _live(kind__in=Page.PAIR_KINDS, path=f"/{b}-to-{a}/").first()
        if mirror is None:
            raise
        return HttpResponsePermanentRedirect(mirror.path)
    if page.kind == Page.ZONE_PAIR:
        return _serve(request, page, preview, lambda: _zone_pair(page, preview))
    if page.kind != Page.CITY_PAIR:
        raise Http404
    return _serve(request, page, preview, lambda: _city_pair(page, preview))


def _city_pair(page: Page, preview: bool):
    t = now()
    a, b = page.city, page.city_b
    f = facts.pair_facts(a, b, t)
    reverse = _live(kind=Page.CITY_PAIR, city=b, city_b=a).first()
    related = list(
        _live(kind=Page.CITY_PAIR)
        .filter((Q(city=a) & ~Q(city_b=b)) | (Q(city_b=b) & ~Q(city=a)))
        .select_related("city", "city_b")
        .order_by("priority")[:6]
    )
    city_pages = {p.key: p for p in _live(kind=Page.CITY, key__in=[a.slug, b.slug])}
    crumbs = []
    if a.slug in city_pages:
        crumbs.append((f"Time in {a.name}", city_pages[a.slug].path))
    crumbs.append((f"{a.name} to {b.name}", page.path))
    seo = Seo(
        f.title,
        f.description,
        page.path,
        indexable=not preview,
        image="pair",
        updated=facts.updated_on([a.timezone, b.timezone], t, page.published_at),
        breadcrumbs=crumbs,
        qa=f.qa,
    )
    context = {
        "seo": seo,
        "f": f,
        "page": page,
        "reverse": reverse,
        "related": related,
        "city_pages": city_pages,
        "fmt_date": facts.fmt_date,
        "clocks": [
            {"name": a.name, "tz": a.timezone, **_clock_data(a.timezone, t)},
            {"name": b.name, "tz": b.timezone, **_clock_data(b.timezone, t)},
        ],
        **planner_context([a.slug, b.slug]),
    }
    return (
        "pages/city_pair.html",
        context,
        facts.expires_at([a.timezone, b.timezone], t, a.timezone),
    )


def _zone_pair(page: Page, preview: bool):
    t = now()
    zp = page.zone_pair
    f = facts.zone_pair_facts(zp, t)
    reverse = _live(kind=Page.ZONE_PAIR, key=f"{zp.to_slug}-to-{zp.from_slug}").first()
    examples = []
    for conv in f.conversions:
        examples += list(
            _live(kind=Page.CITY_PAIR, city__timezone=conv.a.zone, city_b__timezone=conv.b.zone)
            .select_related("city", "city_b")
            .order_by("priority")[:4]
        )
    others = [
        (p.path, f"{p.zone_pair.from_slug.upper()} to {p.zone_pair.to_slug.upper()}")
        for p in _live(kind=Page.ZONE_PAIR, key__startswith=f"{zp.from_slug}-to-")
        .exclude(pk=page.pk)
        .select_related("zone_pair")
        .order_by("priority")[:6]
    ]
    seo = Seo(
        f.title,
        f.description,
        page.path,
        indexable=not preview,
        image="zone",
        updated=facts.updated_on(f.zones, t, page.published_at),
        breadcrumbs=[(f"{f.a_abbr} to {f.b_abbr}", page.path)],
        qa=f.qa,
    )
    # The planner opens with the pair's zones as rows: every meaning of the first abbreviation
    # (two for a shared one like AST), then every meaning of the second.
    convs = f.conversions
    rows = list(dict.fromkeys([c.a.row for c in convs] + [c.b.row for c in convs]))
    context = {
        "seo": seo,
        "f": f,
        "page": page,
        "reverse": reverse,
        "examples": list(dict.fromkeys(examples))[:6],
        "others": others,
        **planner_context(rows),
    }
    return "pages/zone_pair.html", context, facts.expires_at(f.zones, t)


# ------------------------------------------------------------- home and planner


def _static_seo(page: Page, preview: bool, title: str, description: str, **kwargs) -> Seo:
    crumbs = [] if page.key == "home" else [(STATIC_PAGES[page.key][1], page.path)]
    return Seo(
        title,
        description,
        page.path,
        indexable=not preview,
        updated=facts.updated_on([], now(), page.published_at),
        breadcrumbs=crumbs,
        **kwargs,
    )


# Home page link groups, west to east. Continents are GeoNames' (so Istanbul is in Asia).
CONTINENTS = [
    (("NA", "SA"), "Americas"),
    (("EU",), "Europe"),
    (("AF",), "Africa"),
    (("AS",), "Asia"),
    (("OC",), "Oceania"),
]


def _group(pages, key):
    """Pages grouped by key, groups in the order of their first page."""
    groups = {}
    for p in pages:
        groups.setdefault(key(p), []).append(p)
    return list(groups.items())


def home_groups(wave1):
    """The home page's links to every wave-1 page, grouped so they can be scanned: cities by
    continent, city pairs by their first city, zone pairs by their first abbreviation."""
    cities = [p for p in wave1 if p.kind == Page.CITY]
    by_continent = []
    for codes, label in CONTINENTS:
        found = [p for p in cities if p.city.country.continent in codes]
        if found:
            by_continent.append((label, found))
    placed = {p.pk for _, found in by_continent for p in found}
    rest = [p for p in cities if p.pk not in placed]
    if rest:
        by_continent.append(("Other", rest))
    return {
        "city_count": len(cities),
        "zone_count": sum(p.kind == Page.ZONE_PAIR for p in wave1),
        "pair_count": sum(p.kind == Page.CITY_PAIR for p in wave1),
        "city_groups": by_continent,
        "pair_groups": _group([p for p in wave1 if p.kind == Page.CITY_PAIR], lambda p: p.city),
        "zone_groups": _group(
            [p for p in wave1 if p.kind == Page.ZONE_PAIR], lambda p: p.zone_pair.from_slug
        ),
    }


def home(request):
    page, preview = _static_find(request, "home")

    def build():
        wave1 = list(
            Page.objects.live()
            .filter(wave=1)
            .exclude(kind=Page.STATIC)
            .select_related("city__country", "city_b", "zone_pair")
            .order_by("priority")
        )
        seo = _static_seo(
            page,
            preview,
            "World clock, time zone converter and meeting planner",
            "Compare the time in several cities, find the hours when everyone is at work, and "
            "see each city's weekend days and next clock change.",
            image="home",
            organization=True,
        )
        context = {
            "seo": seo,
            **home_groups(wave1),
            **planner_context(),
        }
        return "pages/home.html", context, None

    return _serve(request, page, preview, build)


# ----------------------------------------------------------------- static pages


STATIC_DESCRIPTIONS = {
    "about": (
        "About this site",
        "What this world clock and meeting planner does, where its "
        "times come from, and how to report a wrong time.",
    ),
    "how-it-works": (
        "How it works: data sources and updates",
        "Where the times, clock "
        "changes, weekend days and city names come from, how often each is "
        "updated.",
    ),
    "contact": (
        "Contact",
        "How to get in touch and report a wrong time or weekend.",
    ),
    "privacy": (
        "Privacy",
        "What this site stores in your browser and what it sends anywhere else.",
    ),
    "terms": ("Terms of use", "The terms for using this world clock and meeting planner."),
}


def static_page(request, key):
    page, preview = _static_find(request, key)
    title, description = STATIC_DESCRIPTIONS[key]

    def build():
        context = {"seo": _static_seo(page, preview, title, description)}
        if key == "how-it-works":
            rules = WeekendRule.objects.aggregate(
                countries=Count("pk", filter=Q(region=None)),
                regions=Count("pk", filter=~Q(region=None)),
                verified=Count("pk", filter=Q(status="verified")),
                default=Count("pk", filter=Q(status="default")),
                review=Count("pk", filter=Q(status="needs_review")),
            )
            context |= {
                "tzdata": timemath.tzdata_version(),
                "cities": City.objects.count(),
                "rules": rules,
            }
        return f"pages/static/{key}.html", context, None

    return _serve(request, page, preview, build)


# ---------------------------------------------------------------------- search


def search(request):
    """City search for people without JavaScript, and from the 404 page. Never indexed."""
    q = request.GET.get("q", "").strip()[:80]
    results = [dict(r) for r in cached_search(q, 20)] if q else []
    live = {
        p.key: p.path
        for p in Page.objects.live().filter(kind=Page.CITY, key__in=[r["slug"] for r in results])
    }
    for r in results:
        r["page"] = live.get(r["slug"])
    seo = Seo("Find a city", "Search every city in the database.", "/search/", indexable=False)
    response = render(request, "pages/search.html", {"seo": seo, "q": q, "results": results})
    response["X-Robots-Tag"] = "noindex"
    return response


# ------------------------------------------------------------- sitemaps and robots


def _lastmod(page: Page, t: datetime) -> str:
    zones = []
    if page.city_id:
        zones.append(page.city.timezone)
    if page.city_b_id:
        zones.append(page.city_b.timezone)
    return facts.updated_on(zones, t, page.published_at).isoformat()


def _sitemap_pages(kind: str):
    return (
        Page.objects.live().filter(kind=kind).select_related("city", "city_b").order_by("priority")
    )


@require_GET
def sitemap_index(request):
    def build():
        t = now()
        files = []
        for name, kind in SITEMAP_TYPES.items():
            pages = list(_sitemap_pages(kind))
            for n in range(0, len(pages), SITEMAP_LIMIT):
                chunk = pages[n : n + SITEMAP_LIMIT]
                files.append(
                    {
                        "loc": absolute(f"/sitemaps/{name}-{n // SITEMAP_LIMIT + 1}.xml"),
                        "lastmod": max(_lastmod(p, t) for p in chunk),
                    }
                )
        return render_to_string("pages/sitemap_index.xml", {"files": files}), None

    return HttpResponse(cached_html("/sitemap.xml", build), content_type="application/xml")


@require_GET
def sitemap(request, name, number):
    if name not in SITEMAP_TYPES or number < 1:
        raise Http404

    def build():
        t = now()
        pages = list(_sitemap_pages(SITEMAP_TYPES[name]))
        chunk = pages[(number - 1) * SITEMAP_LIMIT : number * SITEMAP_LIMIT]
        if not chunk:
            return "", None
        urls = [{"loc": absolute(p.path), "lastmod": _lastmod(p, t)} for p in chunk]
        return render_to_string("pages/sitemap.xml", {"urls": urls}), None

    xml = cached_html(f"/sitemaps/{name}-{number}.xml", build)
    if not xml:
        raise Http404
    return HttpResponse(xml, content_type="application/xml")


# Search and answer crawlers (always allowed) and AI training crawlers (a setting). Checked
# against each vendor's crawler documentation on 5 December 2026; see docs/decisions.md.
SEARCH_CRAWLERS = [
    "Googlebot",
    "Bingbot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "Claude-SearchBot",
    "Claude-User",
    "PerplexityBot",
    "Perplexity-User",
]
TRAINING_CRAWLERS = ["GPTBot", "ClaudeBot", "Google-Extended", "CCBot"]
DISALLOWED = ["/api/", "/ics/"]


@require_GET
def robots_txt(request):
    lines = [
        "# Search engines and AI answer engines are welcome:",
        f"# {', '.join(SEARCH_CRAWLERS)}.",
        "# AI training crawlers are "
        + ("allowed too." if settings.ROBOTS_ALLOW_AI_TRAINING else "refused below."),
        "",
        "User-agent: *",
        *[f"Disallow: {p}" for p in DISALLOWED],
        "Allow: /",
        "",
    ]
    if not settings.ROBOTS_ALLOW_AI_TRAINING:
        lines += [*[f"User-agent: {bot}" for bot in TRAINING_CRAWLERS], "Disallow: /", ""]
    lines.append(f"Sitemap: {absolute('/sitemap.xml')}")
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")


@require_GET
def llms_txt(request):
    """A plain-text summary of the site for AI tools (the proposed /llms.txt format)."""

    def build():
        live = list(
            Page.objects.live()
            .select_related("city__country", "city_b", "zone_pair")
            .order_by("priority")
        )

        def links(kind, label):
            return [(label(p), absolute(p.path)) for p in live if p.kind == kind]

        context = {
            "SITE_NAME": settings.SITE_NAME,
            "tzdata": timemath.tzdata_version(),
            "static": links(Page.STATIC, lambda p: STATIC_PAGES[p.key][1]),
            "cities": links(Page.CITY, lambda p: f"Time in {p.city.name}, {p.city.country.name}"),
            "city_pairs": links(Page.CITY_PAIR, lambda p: f"{p.city.name} to {p.city_b.name} time"),
            "zone_pairs": links(
                Page.ZONE_PAIR,
                lambda p: f"{p.zone_pair.from_slug.upper()} to {p.zone_pair.to_slug.upper()}",
            ),
        }
        return render_to_string("pages/llms.txt", context), None

    return HttpResponse(cached_html("/llms.txt", build), content_type="text/plain; charset=utf-8")


@require_GET
def indexnow_key(request):
    return HttpResponse(settings.INDEXNOW_KEY, content_type="text/plain; charset=utf-8")
