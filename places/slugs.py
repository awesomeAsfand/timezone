"""City slugs: assigned once, never changed.

Rules (BRIEF: lowercase ASCII, accents removed, region or country added on a clash):
0. A top city's preferred slug (data/top_cities.csv) comes first if it is free:
   "cologne" rather than GeoNames' "Köln", "new-york" rather than "New York City".
1. The base slug is the city's name, folded: "São Paulo" -> "sao-paulo".
2. A city keeps the bare base slug only if no other city shares that base, or if it is the
   highest-ranked top city among those that do ("london" is London, England; London,
   Ontario becomes "london-ontario").
3. Otherwise the first free of: base-region, base-country, base-region-country,
   base-geonameid ("portland-oregon", "portland-maine").
4. Bigger and higher-ranked cities choose first, so they get the shorter slugs.
5. A slug never contains "-to-", which separates the two cities in pair URLs.

A slug already stored is never changed by this module, except with reset=True, which is
for development before anything is published.
"""

from collections import defaultdict

from django.db import transaction
from django.db.models import F

from .models import City
from .text import slugify


def _base(city: City) -> str:
    base = slugify(city.ascii_name or city.name) or f"city-{city.geonameid}"
    return base.replace("-to-", "-")


def _candidates(city: City, group: list[City]) -> list[str]:
    base = _base(city)
    ranked = [c for c in group if c.page_rank is not None]
    primary = min(ranked, key=lambda c: c.page_rank) if ranked else None

    options = [city.preferred_slug] if city.preferred_slug else []
    if len(group) == 1 or primary is city:
        options.append(base)
    region = slugify(city.region.ascii_name) if city.region_id else ""
    country = city.country.slug
    if region and region != base:
        options.append(f"{base}-{region}")
    options.append(f"{base}-{country}")
    if region and region != base:
        options.append(f"{base}-{region}-{country}")
    options.append(f"{base}-{city.geonameid}")
    return [o.replace("-to-", "-") for o in options]


@transaction.atomic
def assign_slugs(reset: bool = False) -> int:
    """Give every city without a slug one. Returns how many slugs were assigned."""
    if reset:
        City.objects.update(slug=None)

    cities = list(
        City.objects.select_related("region", "country").order_by(
            F("page_rank").asc(nulls_last=True), "-population", "geonameid"
        )
    )
    groups = defaultdict(list)
    for city in cities:
        groups[_base(city)].append(city)

    taken = {c.slug for c in cities if c.slug}
    changed = []
    for city in cities:
        if city.slug:
            continue
        for option in _candidates(city, groups[_base(city)]):
            if option not in taken:
                city.slug = option
                taken.add(option)
                changed.append(city)
                break

    City.objects.bulk_update(changed, ["slug"], batch_size=2000)
    return len(changed)
