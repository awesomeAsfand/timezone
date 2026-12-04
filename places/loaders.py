"""Load the reviewed CSV tables in data/ into the database.

Each loader makes the database match its file exactly (rows missing from the file are
removed), so running it again changes nothing. Bad rows stop the load with a message
naming the line.
"""

import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from django.db import transaction

from .models import City, Country, Region, WeekendRule
from .text import slugify
from .weekends import parse_days

WEEKEND_STATUSES = {"verified", "default", "needs_review"}


class DataError(Exception):
    pass


@dataclass
class LoadResult:
    loaded: int = 0
    skipped: int = 0
    warnings: list[str] = field(default_factory=list)


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(line for line in fh if not line.startswith("#")))
    return rows


@transaction.atomic
def load_weekends(path: Path) -> LoadResult:
    """data/weekends.csv: country_code, region_code, region_name, weekend, status,
    source_url, checked_on, notes."""
    result = LoadResult()
    countries = set(Country.objects.values_list("code", flat=True))
    keep = []
    for line, row in enumerate(read_csv(path), start=2):
        code = row["country_code"].strip().upper()
        if code not in countries:
            result.skipped += 1
            result.warnings.append(f"line {line}: country {code} is not in the database")
            continue
        region = None
        if row["region_code"].strip():
            region = Region.objects.filter(country_id=code, code=row["region_code"].strip()).first()
            if region is None:
                raise DataError(f"{path.name} line {line}: no region {code}.{row['region_code']}")
        try:
            days = parse_days(row["weekend"])
            checked = date.fromisoformat(row["checked_on"].strip())
        except ValueError as exc:
            raise DataError(f"{path.name} line {line}: {exc}") from exc
        status = row["status"].strip()
        if status not in WEEKEND_STATUSES:
            raise DataError(f"{path.name} line {line}: status must be one of {WEEKEND_STATUSES}")
        if not row["source_url"].strip().startswith("https://"):
            raise DataError(f"{path.name} line {line}: source_url must be an https:// link")

        rule, _ = WeekendRule.objects.update_or_create(
            country_id=code,
            region=region,
            defaults={
                "days": days,
                "status": status,
                "source_url": row["source_url"].strip(),
                "checked_on": checked,
                "notes": row.get("notes", "").strip(),
            },
        )
        keep.append(rule.pk)
        result.loaded += 1

    WeekendRule.objects.exclude(pk__in=keep).delete()
    missing = Country.objects.exclude(
        code__in=WeekendRule.objects.filter(region=None).values("country_id")
    ).values_list("code", flat=True)
    if missing:
        result.warnings.append(f"no weekend row for: {', '.join(sorted(missing))}")
    return result


@transaction.atomic
def load_top_cities(path: Path, allow_missing: bool = False) -> LoadResult:
    """data/top_cities.csv: page_rank, pair_rank, geonameid, name, region, country_code,
    population, timezone, slug, short_code, reason. Name, region, population and timezone
    are there for reading only; the loader checks the country."""
    result = LoadResult()
    rows = read_csv(path)
    by_id = {
        c.geonameid: c
        for c in City.objects.filter(geonameid__in=[int(r["geonameid"]) for r in rows])
    }
    seen_page, seen_pair, seen_code, seen_slug = set(), set(), set(), set()
    updates = []
    for line, row in enumerate(rows, start=2):
        gid = int(row["geonameid"])
        city = by_id.get(gid)
        if city is None:
            if allow_missing:
                result.skipped += 1
                continue
            raise DataError(
                f"{path.name} line {line}: no city with geonameid {gid} ({row['name']})"
            )
        if city.country_id != row["country_code"].strip().upper():
            raise DataError(
                f"{path.name} line {line}: {row['name']} is in {city.country_id}, "
                f"not {row['country_code']}"
            )
        page_rank = int(row["page_rank"])
        pair_rank = int(row["pair_rank"]) if row["pair_rank"].strip() else None
        code = row["short_code"].strip().lower() or None
        slug = row.get("slug", "").strip()
        if slug and (slug != slugify(slug) or "-to-" in slug):
            raise DataError(f"{path.name} line {line}: {slug!r} is not a valid city slug")
        for value, seen, label in [
            (page_rank, seen_page, "page_rank"),
            (pair_rank, seen_pair, "pair_rank"),
            (code, seen_code, "short_code"),
            (slug or None, seen_slug, "slug"),
        ]:
            if value is not None and value in seen:
                raise DataError(f"{path.name} line {line}: duplicate {label} {value}")
            seen.add(value)
        if city.slug and slug and city.slug != slug:
            result.warnings.append(
                f"{city.name} already has the slug {city.slug!r}; {slug!r} is not applied "
                "(slugs never change)"
            )
        city.page_rank, city.pair_rank, city.short_code = page_rank, pair_rank, code
        city.preferred_slug = slug
        updates.append(city)

    City.objects.exclude(pk__in=[c.pk for c in updates]).filter(page_rank__isnull=False).update(
        page_rank=None, pair_rank=None, short_code=None, preferred_slug=""
    )
    # Clear codes first so swapping two codes between cities does not hit the unique index.
    City.objects.filter(pk__in=[c.pk for c in updates]).update(short_code=None)
    City.objects.bulk_update(updates, ["page_rank", "pair_rank", "short_code", "preferred_slug"])
    result.loaded = len(updates)
    return result
