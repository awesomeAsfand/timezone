"""Weekend days for a city: the region rule, else the country rule, else Saturday-Sunday."""

from datetime import date

from .models import WEEKDAY_NAMES, City, WeekendRule

DEFAULT_WEEKEND = (6, 7)  # Saturday, Sunday (ISO weekdays)


def parse_days(text: str) -> list[int]:
    """'fri,sat' -> [5, 6]. Raises ValueError on unknown or repeated day names."""
    days = []
    for part in text.split(","):
        name = part.strip().lower()
        if name not in WEEKDAY_NAMES:
            raise ValueError(f"Unknown weekday {part!r}; use {', '.join(WEEKDAY_NAMES)}.")
        day = WEEKDAY_NAMES.index(name) + 1
        if day in days:
            raise ValueError(f"Weekday {name!r} is listed twice.")
        days.append(day)
    if not days:
        raise ValueError("At least one weekend day is needed.")
    return sorted(days)


def format_days(days) -> str:
    return ",".join(WEEKDAY_NAMES[d - 1] for d in sorted(days))


def weekend_for(city: City) -> tuple[int, ...]:
    """The weekend days (ISO weekdays) that apply in a city."""
    rules = {
        rule.region_id: rule.days for rule in WeekendRule.objects.filter(country_id=city.country_id)
    }
    if city.region_id in rules:
        return tuple(rules[city.region_id])
    if None in rules:
        return tuple(rules[None])
    return DEFAULT_WEEKEND


def is_weekend(day: date, weekend_days, override=None) -> bool:
    """Whether a local date falls on a weekend; a per-city override wins."""
    days = override if override is not None else weekend_days
    return day.isoweekday() in days


def weekend_rules() -> dict:
    """Every rule as {(country_code, region_id or None): (days...)}, cached until the next
    import or table load (the key follows the search version, which both bump)."""
    from django.core.cache import cache

    from .search import search_version

    key = f"weekend-rules:{search_version()}"
    rules = cache.get(key)
    if rules is None:
        rules = {
            (rule.country_id, rule.region_id): tuple(rule.days)
            for rule in WeekendRule.objects.all()
        }
        cache.set(key, rules, 24 * 3600)
    return rules


def weekend_from_rules(rules: dict, country_code: str, region_id) -> tuple[int, ...]:
    """Same answer as weekend_for, from a preloaded rules dict (no query per city)."""
    if region_id is not None and (country_code, region_id) in rules:
        return rules[(country_code, region_id)]
    return rules.get((country_code, None), DEFAULT_WEEKEND)
