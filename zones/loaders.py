"""Load data/abbreviations.csv and data/abbreviation_pairs.csv.

Every offset in the file is checked against the zone's real offsets from tzdata, so a
typo cannot reach a page.
"""

import re
from datetime import UTC, datetime

from django.db import transaction

from places.loaders import DataError, LoadResult, read_csv

from .models import AbbreviationPair, ZoneAbbreviation
from .timemath import offset_minutes, zone

KINDS = {"standard", "daylight", "generic", "fixed"}
OFFSET_RE = re.compile(r"^([+-])(\d{2}):(\d{2})$")


def parse_offset(text: str) -> int:
    match = OFFSET_RE.match(text.strip())
    if not match:
        raise ValueError(f"offset {text!r} must look like +05:30 or -03:00")
    sign, hours, minutes = match.groups()
    total = int(hours) * 60 + int(minutes)
    return -total if sign == "-" else total


def seasonal_offsets(tz: str, year: int) -> tuple[int, int]:
    """(standard, daylight) offsets of a zone in a year: smallest and largest of mid-January
    and mid-July. Equal for zones without clock changes."""
    jan = offset_minutes(tz, datetime(year, 1, 15, 12, tzinfo=UTC))
    jul = offset_minutes(tz, datetime(year, 7, 15, 12, tzinfo=UTC))
    return min(jan, jul), max(jan, jul)


def check_offset(kind: str, offset: int | None, tz: str, year: int) -> str | None:
    """An error message if the stated offset does not match the zone, else None."""
    standard, daylight = seasonal_offsets(tz, year)
    if kind == "standard" and offset != standard:
        return f"standard offset is {standard} minutes in {tz}, file says {offset}"
    if kind == "daylight":
        if standard == daylight:
            return f"{tz} has no daylight saving time"
        if offset != daylight:
            return f"daylight offset is {daylight} minutes in {tz}, file says {offset}"
    if kind == "fixed" and (standard != offset or daylight != offset):
        return f"{tz} is not fixed at {offset} minutes"
    return None


@transaction.atomic
def load_abbreviations(path, year: int | None = None) -> LoadResult:
    """abbr, name, kind, utc_offset, zone, primary, used_in, notes."""
    year = year or datetime.now(UTC).year
    result = LoadResult()
    keep = []
    for line, row in enumerate(read_csv(path), start=2):
        abbr, kind, tz = row["abbr"].strip(), row["kind"].strip(), row["zone"].strip()
        where = f"{path.name} line {line} ({abbr})"
        if kind not in KINDS:
            raise DataError(f"{where}: kind must be one of {sorted(KINDS)}")
        try:
            zone(tz)
        except Exception as exc:
            raise DataError(f"{where}: unknown zone {tz!r}") from exc
        offset = None
        if kind != "generic":
            try:
                offset = parse_offset(row["utc_offset"])
            except ValueError as exc:
                raise DataError(f"{where}: {exc}") from exc
            problem = check_offset(kind, offset, tz, year)
            if problem:
                raise DataError(f"{where}: {problem}")

        item, _ = ZoneAbbreviation.objects.update_or_create(
            slug=abbr.lower(),
            name=row["name"].strip(),
            defaults={
                "abbr": abbr,
                "kind": kind,
                "utc_offset_minutes": offset,
                "zone": tz,
                "is_primary": False,  # set below, after every row is in
                "used_in": row["used_in"].strip(),
                "notes": row["notes"].strip(),
            },
        )
        keep.append((item, row["primary"].strip().lower() in {"yes", "true", "1"}))
        result.loaded += 1

    ZoneAbbreviation.objects.exclude(pk__in=[i.pk for i, _ in keep]).delete()
    primaries = {}
    for item, primary in keep:
        if primary:
            if item.slug in primaries:
                raise DataError(f"{path.name}: {item.abbr} has more than one primary meaning")
            primaries[item.slug] = item.pk
    for slug in {i.slug for i, _ in keep}:
        if slug not in primaries:
            raise DataError(f"{path.name}: {slug.upper()} needs exactly one row marked primary")
    ZoneAbbreviation.objects.filter(pk__in=primaries.values()).update(is_primary=True)
    return result


@transaction.atomic
def load_abbreviation_pairs(path) -> LoadResult:
    """rank, from, to, corridor. Both abbreviations must exist."""
    result = LoadResult()
    known = set(ZoneAbbreviation.objects.values_list("slug", flat=True))
    keep = []
    for line, row in enumerate(read_csv(path), start=2):
        a, b = row["from"].strip().lower(), row["to"].strip().lower()
        if a not in known or b not in known:
            raise DataError(f"{path.name} line {line}: unknown abbreviation in {a}-to-{b}")
        if a == b:
            raise DataError(f"{path.name} line {line}: {a}-to-{b} pairs a zone with itself")
        pair, _ = AbbreviationPair.objects.update_or_create(
            from_slug=a,
            to_slug=b,
            defaults={"rank": int(row["rank"]), "corridor": row["corridor"].strip()},
        )
        keep.append(pair.pk)
        result.loaded += 1
    AbbreviationPair.objects.exclude(pk__in=keep).delete()
    return result
