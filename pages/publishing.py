"""Which pages exist (sync_pages) and when Google may see them (release_wave).

A wave with an approved list in data/ (wave1.csv, wave2.csv, ...) publishes that list. A wave
without one takes the next pages by priority: sync_pages orders city pages, city pairs and
zone pairs into one queue, mixing them as wave 1 does (7 pairs, 4 cities, 3 zone pairs at a
time), each list in its own rank order.

Pair pages that repeat another page are held (plan_holds, hold_pages) and never published:
the reverse direction of a pair (its facts from the other side), and a same-zone twin (every
figure of another pair, with only a city name changed). A held reverse redirects to the
direction that stays (views.pair_page); a held twin is 404.
"""

import csv
import json
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from places.models import City
from places.weekends import weekend_from_rules, weekend_rules
from zones import timemath
from zones.models import AbbreviationPair

from .cache import bump_pages_version
from .models import Page
from .registry import STATIC_PAGES

MIX = [(Page.CITY_PAIR, 7), (Page.CITY, 4), (Page.ZONE_PAIR, 3)]


def wave_file(wave: int) -> Path:
    """Where a wave's approved list is, if it has one."""
    return Path(settings.DATA_DIR) / f"wave{wave}.csv"


def read_wave(wave: int) -> list[dict]:
    with wave_file(wave).open(encoding="utf-8") as fh:
        return list(csv.DictReader(line for line in fh if not line.startswith("#")))


@dataclass
class SyncResult:
    created: int = 0
    total: int = 0
    conflicts: list[str] = field(default_factory=list)


def _candidates() -> dict[str, list[dict]]:
    static = {key: path for key, (path, _title) in STATIC_PAGES.items()}
    for row in read_wave(1):
        if row["type"] == Page.STATIC:
            static.setdefault(row["key"], row["url"])
    tops = list(
        City.objects.filter(page_rank__isnull=False, slug__isnull=False).order_by("page_rank")
    )
    pair_cities = sorted((c for c in tops if c.pair_rank), key=lambda c: c.pair_rank)
    pairs = [(a, b) for a in pair_cities for b in pair_cities if a.pk != b.pk]
    # Pairs of two higher-ranked cities first; both directions side by side.
    pairs.sort(
        key=lambda p: (
            max(p[0].pair_rank, p[1].pair_rank),
            min(p[0].pair_rank, p[1].pair_rank),
            p[0].pair_rank,
        )
    )
    return {
        Page.STATIC: [{"key": k, "path": p} for k, p in static.items()],
        Page.CITY: [{"key": c.slug, "path": f"/time/{c.slug}/", "city": c} for c in tops],
        Page.CITY_PAIR: [
            {
                "key": f"{a.slug}-to-{b.slug}",
                "path": f"/{a.slug}-to-{b.slug}/",
                "city": a,
                "city_b": b,
            }
            for a, b in pairs
        ],
        Page.ZONE_PAIR: [
            {"key": str(zp), "path": f"/{zp}/", "zone_pair": zp}
            for zp in AbbreviationPair.objects.order_by("rank")
        ],
    }


def _queue(candidates: dict[str, list[dict]]) -> list[tuple[str, dict]]:
    lists = {kind: list(items) for kind, items in candidates.items() if kind != Page.STATIC}
    queue = []
    while any(lists.values()):
        for kind, take in MIX:
            for _ in range(take):
                if lists[kind]:
                    queue.append((kind, lists[kind].pop(0)))
    return queue


@transaction.atomic
def sync_pages() -> SyncResult:
    """Create a Page row for every page the data allows; never unpublish or delete one."""
    result = SyncResult()
    candidates = _candidates()
    ordered = [(Page.STATIC, item) for item in candidates[Page.STATIC]] + _queue(candidates)
    existing = {p.path: p for p in Page.objects.all()}
    by_key = {(p.kind, p.key): p for p in existing.values()}
    to_create, to_update = [], []
    for priority, (kind, item) in enumerate(ordered):
        page = by_key.get((kind, item["key"]))
        if page is None:
            if item["path"] in existing:
                result.conflicts.append(item["path"])
                continue
            page = Page(kind=kind, key=item["key"], path=item["path"])
            to_create.append(page)
            existing[page.path] = page
        page.priority = priority
        page.city = item.get("city")
        page.city_b = item.get("city_b")
        page.zone_pair = item.get("zone_pair")
        if page.pk:
            to_update.append(page)
    Page.objects.bulk_create(to_create, batch_size=2000)
    Page.objects.bulk_update(
        to_update, ["priority", "city", "city_b", "zone_pair"], batch_size=2000
    )
    result.created = len(to_create)
    result.total = Page.objects.count()
    bump_pages_version()
    return result


# ------------------------------------------------------------------ held pages


@dataclass(frozen=True)
class Hold:
    page: Page
    reason: str  # Page.HELD_TWIN or Page.HELD_REVERSE
    instead: Page  # the page that stays


class Clocks:
    """What two pair pages are compared on, worked out once per run: each zone's UTC offsets
    over the next 12 months, and each city's weekend days."""

    def __init__(self, now: datetime | None = None):
        self.start = now or timezone.now()
        self.end = self.start + timedelta(days=366)
        self._zones: dict[str, tuple] = {}
        self._rules: dict | None = None

    def zone(self, tz: str) -> tuple:
        """The offset now and every change in the next 12 months. Two zones with the same
        answer keep the same time, whatever their names: America/Toronto and America/New_York."""
        if tz not in self._zones:
            changes = timemath.transitions_between(tz, self.start, self.end)
            self._zones[tz] = (
                timemath.offset_minutes(tz, self.start),
                tuple((t.instant, t.offset_after) for t in changes),
            )
        return self._zones[tz]

    def keeps_same_time(self, tz_a: str, tz_b: str) -> bool:
        return tz_a == tz_b or self.zone(tz_a) == self.zone(tz_b)

    def side(self, city: City) -> tuple:
        """One end of a city pair: its clocks and its weekend days."""
        if self._rules is None:
            self._rules = weekend_rules()
        weekend = weekend_from_rules(self._rules, city.country_id, city.region_id)
        return self.zone(city.timezone), tuple(weekend)


def _group(page: Page, clocks: Clocks) -> tuple:
    """Pages with the same group repeat each other; one page per group stays. A group holds
    both directions of a pair (/london-to-new-york/ and /new-york-to-london/) and, for city
    pairs, every same-zone twin of either direction: its two sides, in either order."""
    if page.kind == Page.ZONE_PAIR:
        return ("zone", *sorted([page.zone_pair.from_slug, page.zone_pair.to_slug]))
    if page.kind == Page.CITY_PAIR and settings.HOLD_SAME_ZONE_TWINS:
        return ("city", *sorted([clocks.side(page.city), clocks.side(page.city_b)]))
    if page.kind == Page.CITY_PAIR:
        return ("city", *sorted([page.city_id, page.city_b_id]))
    return ("page", page.pk)


def _is_mirror(page: Page, other: Page) -> bool:
    """Whether page is other's two places in the other order."""
    if page.kind == Page.ZONE_PAIR:
        a, b = page.zone_pair, other.zone_pair
        return (a.from_slug, a.to_slug) == (b.to_slug, b.from_slug)
    return (page.city_id, page.city_b_id) == (other.city_b_id, other.city_id)


def plan_holds(
    candidates: Iterable[Page], live: Iterable[Page] = (), now: datetime | None = None
) -> list[Hold]:
    """Which candidate pair pages to hold so that each group of pages that repeat each other
    keeps one page: a live page if the group has one, otherwise the candidate with the lowest
    priority number. A held page is the "reverse" of the page that stays if it is the same two
    places in the other order, otherwise its "same-zone twin". Pages of other kinds are never
    held. City pairs need city and city_b; zone pairs need zone_pair."""
    clocks = Clocks(now)
    keep: dict[tuple, Page] = {}
    for page in sorted((p for p in live if p.kind in Page.PAIR_KINDS), key=lambda p: p.priority):
        keep.setdefault(_group(page, clocks), page)
    holds = []
    for page in sorted(
        (p for p in candidates if p.kind in Page.PAIR_KINDS), key=lambda p: p.priority
    ):
        winner = keep.setdefault(_group(page, clocks), page)
        if winner is not page:
            reason = Page.HELD_REVERSE if _is_mirror(page, winner) else Page.HELD_TWIN
            holds.append(Hold(page, reason, winner))
    return holds


def _pair_pages(queryset):
    return queryset.filter(kind__in=Page.PAIR_KINDS).select_related("city", "city_b", "zone_pair")


def published_holds(now: datetime | None = None) -> list[Hold]:
    """The published pair pages to hold (hold_pages). Only published pages are compared, so a
    live page is never held because an unpublished page outranks it."""
    return plan_holds(_pair_pages(Page.objects.filter(published=True, held=False)), now=now)


@transaction.atomic
def apply_holds(holds: list[Hold]) -> None:
    """Hold and unpublish the pages. They keep their wave and published_at for history."""
    for reason in {h.reason for h in holds}:
        Page.objects.filter(pk__in=[h.page.pk for h in holds if h.reason == reason]).update(
            held=True, held_reason=reason, published=False
        )
    transaction.on_commit(bump_pages_version)


# ------------------------------------------------------------------ waves


@dataclass
class ReleaseResult:
    wave: int
    pages: list[Page]
    missing: list[str] = field(default_factory=list)  # listed rows with no page here
    skipped: list[Hold] = field(default_factory=list)  # passed over: they repeat another page


def next_wave() -> int:
    return (Page.objects.aggregate(m=Max("wave"))["m"] or 0) + 1


def _listed_wave(wave: int) -> ReleaseResult:
    """The approved list, in its order. From wave 2 on, a listed pair page that would repeat a
    live page or another listed page is passed over (wave 1 was published whole, then held)."""
    wanted = [(row["type"], row["key"]) for row in read_wave(wave)]
    found = {
        (p.kind, p.key): p
        for p in Page.objects.filter(key__in=[k for _, k in wanted]).select_related(
            "city", "city_b", "zone_pair"
        )
    }
    pages = [
        found[w] for w in wanted if w in found and not found[w].published and not found[w].held
    ]
    holds = [] if wave == 1 else plan_holds(pages, _pair_pages(Page.objects.live()))
    passed_over = {h.page.pk for h in holds}
    return ReleaseResult(
        wave,
        [p for p in pages if p.pk not in passed_over],
        [f"{kind} {key}" for kind, key in wanted if (kind, key) not in found],
        holds,
    )


def plan_wave(size: int | None = None) -> ReleaseResult:
    """The next wave, without publishing it: its approved list if it has one (size is then
    ignored), otherwise the next pages by priority. Held pages are never picked; nor is a page
    that would repeat a live page or an earlier page of the same wave (plan_holds)."""
    wave = next_wave()
    if wave_file(wave).exists():
        return _listed_wave(wave)
    size = size or settings.WAVE_SIZE
    queue = list(
        Page.objects.filter(published=False, held=False)
        .exclude(kind=Page.STATIC)
        .select_related("city", "city_b", "zone_pair")
        .order_by("priority")
    )
    holds = {h.page.pk: h for h in plan_holds(queue, _pair_pages(Page.objects.live()))}
    pages = [p for p in queue if p.pk not in holds][:size]
    last_priority = pages[-1].priority if pages else -1
    skipped = [h for h in holds.values() if h.page.priority < last_priority]
    return ReleaseResult(wave, pages, skipped=sorted(skipped, key=lambda h: h.page.priority))


@transaction.atomic
def release(result: ReleaseResult) -> None:
    now = timezone.now()
    Page.objects.filter(pk__in=[p.pk for p in result.pages]).update(
        published=True, wave=result.wave, published_at=now
    )
    for p in result.pages:
        p.published, p.wave, p.published_at = True, result.wave, now
    transaction.on_commit(bump_pages_version)


INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"


def indexnow_ping(urls: list[str]) -> int:
    """Tell IndexNow (Bing, Yandex, Seznam, Naver) about new pages. Returns the HTTP status."""
    body = json.dumps(
        {
            "host": settings.SITE_DOMAIN,
            "key": settings.INDEXNOW_KEY,
            "keyLocation": f"https://{settings.SITE_DOMAIN}/{settings.INDEXNOW_KEY}.txt",
            "urlList": urls[:10000],
        }
    ).encode()
    request = urllib.request.Request(
        INDEXNOW_ENDPOINT,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 (fixed https URL)
        return response.status
