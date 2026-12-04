"""Which pages exist (sync_pages) and when Google may see them (release_wave).

Wave 1 is the approved list in data/wave1.csv. Later waves take the next pages by priority:
sync_pages orders city pages, city pairs and zone pairs into one queue, mixing them as wave 1
does (7 pairs, 4 cities, 3 zone pairs at a time), each list in its own rank order.
"""

import csv
import json
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from places.models import City
from zones.models import AbbreviationPair

from .cache import bump_pages_version
from .models import Page
from .registry import STATIC_PAGES

WAVE1_FILE = "wave1.csv"
MIX = [(Page.CITY_PAIR, 7), (Page.CITY, 4), (Page.ZONE_PAIR, 3)]


def read_wave1(path: Path | None = None) -> list[dict]:
    path = path or Path(settings.DATA_DIR) / WAVE1_FILE
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(line for line in fh if not line.startswith("#")))


@dataclass
class SyncResult:
    created: int = 0
    total: int = 0
    conflicts: list[str] = field(default_factory=list)


def _candidates() -> dict[str, list[dict]]:
    static = {key: path for key, (path, _title) in STATIC_PAGES.items()}
    for row in read_wave1():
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


@dataclass
class ReleaseResult:
    wave: int
    pages: list[Page]
    missing: list[str] = field(default_factory=list)  # wave-1 rows with no page here


def plan_wave(size: int | None = None) -> ReleaseResult:
    """The next wave, without publishing it."""
    last = Page.objects.aggregate(m=Max("wave"))["m"] or 0
    wave = last + 1
    if wave == 1:
        wanted = [(row["type"], row["key"]) for row in read_wave1()]
        found = {(p.kind, p.key): p for p in Page.objects.filter(key__in=[k for _, k in wanted])}
        return ReleaseResult(
            wave,
            [found[w] for w in wanted if w in found and not found[w].published],
            [f"{kind} {key}" for kind, key in wanted if (kind, key) not in found],
        )
    size = size or settings.WAVE_SIZE
    pages = list(
        Page.objects.filter(published=False).exclude(kind=Page.STATIC).order_by("priority")[:size]
    )
    return ReleaseResult(wave, pages)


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
