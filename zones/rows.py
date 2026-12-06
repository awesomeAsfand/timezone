"""Time zone abbreviations as rows of the meeting planner: "PST" as a row of its own.

A standard or daylight abbreviation is a fixed offset by definition: PST is UTC−8 all year,
even in July when Los Angeles is on PDT. Its row uses an IANA zone that never changes from
that offset: Etc/GMT+8 for whole hours (the Etc names have the sign reversed), otherwise a
real zone that keeps the offset all year (Asia/Kolkata for IST), or else a plain fixed
offset, "UTC-03:30" for Newfoundland's NST (timemath.fixed_offset).
A generic abbreviation (ET, PT) follows its zone through clock changes. UTC, the one "fixed"
reference, uses its own zone (Etc/UTC; the loader checks it never moves).

Row slugs start with "tz-": tz-pst, tz-et, and for meanings that share an abbreviation
equally, tz-ast-atlantic and tz-ast-arabia.
"""

from datetime import UTC, datetime, timedelta

from django.core.cache import cache
from django.utils.text import slugify

from . import timemath
from .models import ZoneAbbreviation

PREFIX = "tz-"
STEADY_YEARS = 2
WEEKEND = [6, 7]  # a zone has no country: Saturday and Sunday, changeable in the planner


def _steady(tz: str, offset: int, start: datetime) -> bool:
    end = start + timedelta(days=365 * STEADY_YEARS)
    return timemath.offset_minutes(tz, start) == offset and not timemath.transitions_between(
        tz, start, end
    )


def fixed_zone(offset: int, preferred: str = "", start: datetime | None = None) -> str:
    """A zone that stays at this offset (minutes east of UTC): Etc/GMT±N for whole hours, a
    real zone that keeps the offset for the next two years, or else a plain fixed offset
    written UTC±hh:mm (see timemath.fixed_offset)."""
    if offset % 60 == 0:
        hours = -offset // 60
        return "Etc/GMT" if hours == 0 else f"Etc/GMT{hours:+d}"
    start = start or datetime.now(UTC)
    if preferred and _steady(preferred, offset, start):
        return preferred
    for tz in sorted(timemath.zone_names()):
        if "/" in tz and not tz.startswith("Etc/") and _steady(tz, offset, start):
            return tz
    return f"UTC{timemath.format_offset(offset)}"


def row_slug(m: ZoneAbbreviation) -> str:
    base = f"{PREFIX}{m.slug}"
    return f"{base}-{slugify(m.short_name)}" if m.is_shared else base


def _payload(m: ZoneAbbreviation, tz: str) -> dict:
    if m.kind == "generic":
        about = f"{m.name}, follows clock changes"
    elif m.kind == "fixed":
        about = f"{m.name}, never changes"
    else:
        about = f"{m.name}, always {timemath.format_offset_short(m.utc_offset_minutes)}"
    return {
        "id": 0,
        "slug": row_slug(m),
        "name": f"{m.abbr} ({m.short_name})" if m.is_shared else m.abbr,
        "region": "",
        "country": about,
        "country_code": "",
        "timezone": tz,
        "population": 0,
        "lat": None,
        "lon": None,
        "weekend": WEEKEND,
        "kind": "zone",
        "via": f"Time zone · {about}",
    }


def zone_rows() -> dict[str, dict]:
    """Every abbreviation meaning a search can offer as a row (primary or shared), by slug.
    Cached until the abbreviation table or tzdata changes."""
    from places.search import search_version

    # The leading number changes whenever this code changes which rows exist.
    key = f"zone-rows:2:{search_version()}:{timemath.tzdata_version()}"
    rows = cache.get(key)
    if rows is None:
        rows = {}
        meanings = ZoneAbbreviation.objects.filter(
            kind__in=["standard", "daylight", "generic", "fixed"]
        )
        meanings = meanings.exclude(is_primary=False, is_shared=False)
        for m in meanings.order_by("slug", "utc_offset_minutes"):
            own = m.kind in ("generic", "fixed")  # the zone itself: ET moves, UTC never does
            tz = m.zone if own else fixed_zone(m.utc_offset_minutes, m.zone)
            rows[row_slug(m)] = _payload(m, tz)
        cache.set(key, rows, 24 * 3600)
    return rows


def rows_for(abbr_slug: str) -> list[dict]:
    """The rows for a typed abbreviation ("pst"): the primary meaning, or every shared one."""
    rows = zone_rows()
    exact = rows.get(f"{PREFIX}{abbr_slug}")
    if exact:
        return [exact]
    return [r for s, r in rows.items() if s.startswith(f"{PREFIX}{abbr_slug}-")]
