"""Whole-page caching that never holds a page past a change in its facts.

A page is cached until the first of: the next clock change in any zone it shows, the next
midnight where its "today" figures (sunrise, the conversion table's date) are reckoned, or
24 hours. Cached HTML never contains the current time: live clocks are filled in by
JavaScript from offsets in the page.
"""

from datetime import UTC, datetime

from django.conf import settings
from django.core.cache import cache

from places.search import search_version
from zones.timemath import tzdata_version

VERSION_KEY = "pages-version"
MAX_SECONDS = 24 * 3600
MIN_SECONDS = 60


def pages_version() -> int:
    return cache.get_or_set(VERSION_KEY, 1, timeout=None)


def bump_pages_version() -> None:
    try:
        cache.incr(VERSION_KEY)
    except ValueError:
        cache.set(VERSION_KEY, 2, timeout=None)


def page_key(path: str) -> str:
    # search_version() includes the release, so a deploy starts a fresh page cache too.
    return f"page:{pages_version()}:{search_version()}:{tzdata_version()}:{path}"


def seconds_until(expires: datetime | None, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    if expires is None:
        return MAX_SECONDS
    return int(max(MIN_SECONDS, min(MAX_SECONDS, (expires - now).total_seconds())))


def cached_html(path: str, build):
    """build() -> (html, expires_at or None). Returns html, from the cache when possible."""
    if not settings.PAGE_CACHE:
        return build()[0]
    key = page_key(path)
    html = cache.get(key)
    if html is None:
        html, expires = build()
        cache.set(key, html, seconds_until(expires))
    return html
