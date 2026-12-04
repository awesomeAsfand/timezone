"""Slot links (/meeting/) and calendar files (/ics/): parsing their query strings and writing
the .ics file. Nothing here is stored; every value comes from the address."""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from django.conf import settings

from places.models import City
from zones.rows import PREFIX as ROW_PREFIX
from zones.rows import zone_rows
from zones.timemath import zone

from .facts import fmt_time

TITLE_MAX = 100
DEFAULT_TITLE = "Meeting"
MAX_CITIES = 12
MIN_MINUTES = 15
MAX_MINUTES = 24 * 60
YEARS = range(2000, 2101)

SLUG_RE = re.compile(r"^[a-z0-9-]{1,100}$")
DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
TIME_RE = re.compile(r"^(\d{2}):(\d{2})Z$")
INSTANT_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})Z$")


class BadSlot(ValueError):
    """The address does not describe a slot; the message says why."""


@dataclass
class Slot:
    cities: list[City]
    start: datetime  # UTC
    end: datetime
    title: str = DEFAULT_TITLE

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)

    def lines(self) -> list[str]:
        """'Karachi: Monday 7 December, 2:00 pm – 3:00 pm', one per city."""
        out = []
        for c in self.cities:
            tz = zone(c.timezone)
            a, b = self.start.astimezone(tz), self.end.astimezone(tz)
            day = f"{a:%A} {a.day} {a:%B}"
            end_day = "" if b.date() == a.date() else f" ({b:%A} {b.day} {b:%B})"
            out.append(f"{c.name}: {day}, {fmt_time(a)} – {fmt_time(b)}{end_day}")
        return out

    @property
    def whole_hours(self) -> bool:
        """Whether the planner (whole hours in the first city's time) can show it exactly."""
        local = self.start.astimezone(zone(self.cities[0].timezone)) if self.cities else self.start
        return local.minute == 0 and self.minutes % 60 == 0

    @property
    def path(self) -> str:
        slugs = ",".join(c.slug for c in self.cities)
        return (
            f"/meeting/?c={slugs}&d={self.start:%Y-%m-%d}&t={self.start:%H:%M}Z&len={self.minutes}"
        )


def clean_title(raw: str | None) -> str:
    text = re.sub(r"[\x00-\x1f\x7f]", " ", raw or "")
    text = " ".join(text.split())
    return (text or DEFAULT_TITLE)[:TITLE_MAX]


@dataclass
class ZoneRow:
    """A time zone row (PST, tz-pst) where a city would be: see zones/rows.py."""

    slug: str
    name: str
    timezone: str
    about: str

    @property
    def country(self):  # templates write "name, country"
        return SimpleNamespace(name=self.about)


def parse_cities(raw: str | None) -> list:
    """Known cities and zone rows for the slugs in c=, in order; unknown slugs are left out."""
    slugs = [s for s in dict.fromkeys((raw or "").lower().split(",")) if SLUG_RE.match(s)]
    slugs = slugs[:MAX_CITIES]
    found = {c.slug: c for c in City.objects.filter(slug__in=slugs).select_related("country")}
    if any(s.startswith(ROW_PREFIX) for s in slugs):
        for slug, row in zone_rows().items():
            found[slug] = ZoneRow(slug, row["name"], row["timezone"], row["country"])
    return [found[s] for s in slugs if s in found]


def _instant(y, mo, d, h, mi) -> datetime:
    y, mo, d, h, mi = (int(v) for v in (y, mo, d, h, mi))
    if y not in YEARS:
        raise BadSlot("The year must be between 2000 and 2100.")
    try:
        return datetime(y, mo, d, h, mi, tzinfo=UTC)
    except ValueError as exc:
        raise BadSlot("That date or time does not exist.") from exc


def _check_length(minutes: int) -> None:
    if not MIN_MINUTES <= minutes <= MAX_MINUTES:
        raise BadSlot("A meeting must last between 15 minutes and 24 hours.")


def parse_slot_link(params) -> Slot:
    """/meeting/?c=karachi,london&d=2026-12-07&t=09:00Z&len=60 (d and t in UTC)."""
    cities = parse_cities(params.get("c"))
    if not cities:
        raise BadSlot("The link names no city this site knows.")
    date_match = DATE_RE.match(params.get("d", ""))
    time_match = TIME_RE.match(params.get("t", ""))
    if not date_match or not time_match:
        raise BadSlot("The link's date or time is not in the expected form.")
    start = _instant(*date_match.groups(), *time_match.groups())
    raw_len = params.get("len", "60")
    if not raw_len.isdigit():
        raise BadSlot("The meeting length must be a number of minutes.")
    minutes = int(raw_len)
    _check_length(minutes)
    return Slot(cities, start, start + timedelta(minutes=minutes))


def parse_ics_request(params) -> Slot:
    """/ics/?start=2026-12-07T09:00Z&end=2026-12-07T10:00Z&title=...&c=karachi,london"""
    start_match = INSTANT_RE.match(params.get("start", ""))
    end_match = INSTANT_RE.match(params.get("end", ""))
    if not start_match or not end_match:
        raise BadSlot("start and end must look like 2026-12-07T09:00Z (UTC).")
    start, end = _instant(*start_match.groups()), _instant(*end_match.groups())
    _check_length(int((end - start).total_seconds() // 60))
    return Slot(parse_cities(params.get("c")), start, end, clean_title(params.get("title")))


# ----------------------------------------------------------------------- .ics


def _escape(text: str) -> str:
    """RFC 5545 TEXT: backslash, semicolon, comma and newlines are escaped."""
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Lines longer than 75 octets continue on the next line after CRLF and a space,
    never splitting a UTF-8 character."""
    out, current = [], b""
    for ch in line:
        encoded = ch.encode()
        limit = 75 if not out else 74  # continuation lines start with a space
        if len(current) + len(encoded) > limit:
            out.append(current.decode())
            current = b""
        current += encoded
    out.append(current.decode())
    return "\r\n ".join(out)


def _stamp(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def ics(slot: Slot, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    link = f"https://{settings.SITE_DOMAIN}{slot.path}" if slot.cities else ""
    description = "\n".join([*slot.lines(), *([f"\nEvery time zone: {link}"] if link else [])])
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:-//{settings.SITE_NAME}//Meeting planner//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uuid.uuid4()}@{settings.SITE_DOMAIN}",
        f"DTSTAMP:{_stamp(now)}",
        f"DTSTART:{_stamp(slot.start)}",
        f"DTEND:{_stamp(slot.end)}",
        f"SUMMARY:{_escape(slot.title)}",
        *([f"DESCRIPTION:{_escape(description)}"] if description else []),
        *([f"URL:{link}"] if link else []),
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "".join(_fold(line) + "\r\n" for line in lines)
