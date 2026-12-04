"""Server-side time maths, using zoneinfo and the pinned tzdata package.

Every server calculation goes through this module. Its behaviour is pinned by
tests/fixtures/time_cases.json, which the planner's JavaScript must pass too.

Rules for local times that do not map to exactly one instant (clock-change days):
- A skipped local time (the hour lost in spring) moves forward by the size of the jump:
  02:30 on a day New York jumps from 02:00 to 03:00 means 03:30 EDT.
- A repeated local time (the hour played twice in autumn) means the earlier instant.
These match JavaScript's Temporal "compatible" disambiguation, which the planner uses.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

SCAN_STEP = timedelta(hours=1)


@lru_cache(maxsize=2048)
def zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def _require_aware(instant: datetime) -> datetime:
    if instant.tzinfo is None:
        raise ValueError("Instants must be timezone-aware (use UTC).")
    return instant


def offset_minutes(tz: str, instant: datetime) -> int:
    """UTC offset in minutes of a zone at an instant: Asia/Kolkata -> 330."""
    offset = _require_aware(instant).astimezone(zone(tz)).utcoffset()
    return int(offset.total_seconds() // 60)


def format_offset(minutes: int) -> str:
    """330 -> '+05:30', -210 -> '-03:30', 0 -> '+00:00'."""
    sign = "-" if minutes < 0 else "+"
    hours, mins = divmod(abs(minutes), 60)
    return f"{sign}{hours:02d}:{mins:02d}"


def format_offset_short(minutes: int) -> str:
    """For prose: 330 -> 'UTC+5:30', -300 -> 'UTC−5', 0 -> 'UTC+0'."""
    sign = "−" if minutes < 0 else "+"
    hours, mins = divmod(abs(minutes), 60)
    return f"UTC{sign}{hours}" + (f":{mins:02d}" if mins else "")


@dataclass(frozen=True)
class LocalTime:
    local: datetime  # naive local wall-clock time
    offset_minutes: int
    is_dst: bool
    tzname: str

    @property
    def weekday(self) -> int:
        """ISO weekday, Monday = 1."""
        return self.local.isoweekday()


def local_time(tz: str, instant: datetime) -> LocalTime:
    aware = _require_aware(instant).astimezone(zone(tz))
    return LocalTime(
        local=aware.replace(tzinfo=None),
        offset_minutes=int(aware.utcoffset().total_seconds() // 60),
        is_dst=bool(aware.dst()),
        tzname=aware.tzname() or "",
    )


def to_utc(tz: str, local: datetime) -> datetime:
    """Convert a naive local wall-clock time to a UTC instant (rules in the module doc)."""
    if local.tzinfo is not None:
        raise ValueError("Pass a naive local time.")
    # fold=0 gives exactly the documented rules: for a skipped time it applies the offset
    # in force before the jump (so the result lands after it); for a repeated time it
    # picks the first occurrence.
    return local.replace(tzinfo=zone(tz), fold=0).astimezone(UTC)


def is_skipped(tz: str, local: datetime) -> bool:
    """True when this local time does not exist (spring-forward gap)."""
    back = to_utc(tz, local).astimezone(zone(tz)).replace(tzinfo=None)
    return back != local


def is_repeated(tz: str, local: datetime) -> bool:
    """True when this local time happens twice (autumn overlap)."""
    first = local.replace(tzinfo=zone(tz), fold=0).utcoffset()
    second = local.replace(tzinfo=zone(tz), fold=1).utcoffset()
    return first != second and not is_skipped(tz, local)


@dataclass(frozen=True)
class Transition:
    instant: datetime  # UTC
    offset_before: int  # minutes
    offset_after: int

    @property
    def change_minutes(self) -> int:
        return self.offset_after - self.offset_before


def transitions(tz: str, start: datetime, end: datetime) -> list[Transition]:
    """Every UTC-offset change in [start, end), found to the second."""
    start, end = _require_aware(start).astimezone(UTC), _require_aware(end).astimezone(UTC)
    found = []
    t = start
    before = offset_minutes(tz, t)
    while t < end:
        nxt = min(t + SCAN_STEP, end)
        after = offset_minutes(tz, nxt)
        if after != before:
            lo, hi = t, nxt  # offset(lo) == before, offset(hi) != before
            while hi - lo > timedelta(seconds=1):
                mid = lo + (hi - lo) / 2
                if offset_minutes(tz, mid) == before:
                    lo = mid
                else:
                    hi = mid
            instant = hi.replace(microsecond=0)
            if offset_minutes(tz, instant) == before:  # rounding guard
                instant += timedelta(seconds=1)
            found.append(Transition(instant, before, offset_minutes(tz, instant)))
            before = after
        t = nxt
    return found


def next_transition(tz: str, after: datetime, horizon_days: int = 400) -> Transition | None:
    """The first clock change after an instant, or None if none within the horizon."""
    found = transitions(tz, after, after + timedelta(days=horizon_days))
    return found[0] if found else None


def gap_minutes(tz_from: str, tz_to: str, instant: datetime) -> int:
    """How far ahead tz_to is of tz_from at an instant (negative if behind)."""
    return offset_minutes(tz_to, instant) - offset_minutes(tz_from, instant)


def tzdata_version() -> str:
    """The IANA release the server uses, such as '2026f' (from the pinned tzdata package)."""
    import tzdata

    return tzdata.IANA_VERSION


@lru_cache(maxsize=1)
def zone_names() -> frozenset[str]:
    from zoneinfo import available_timezones

    return frozenset(available_timezones())


def year_transitions(tz: str, year: int) -> list[Transition]:
    """Every clock change of a zone in one calendar year (UTC), cached per tzdata release.

    The result for a past or future year never changes until tzdata does, so it is kept
    without expiry; the cache key carries the tzdata version.
    """
    from django.core.cache import cache

    key = f"zone-year:{tzdata_version()}:{tz}:{year}"
    found = cache.get(key)
    if found is None:
        found = transitions(
            tz, datetime(year, 1, 1, tzinfo=UTC), datetime(year + 1, 1, 1, tzinfo=UTC)
        )
        cache.set(key, found, timeout=None)
    return found


def transitions_between(tz: str, start: datetime, end: datetime) -> list[Transition]:
    """Clock changes in [start, end), assembled from the cached years."""
    found = []
    for year in range(start.astimezone(UTC).year, end.astimezone(UTC).year + 1):
        found.extend(t for t in year_transitions(tz, year) if start <= t.instant < end)
    return found
