"""The facts on city, city-pair and zone-pair pages, and the sentences that state them.

Every figure a page shows comes from here, so the answer sentence, the Q&A block, the title
and the tables cannot disagree. Nothing here depends on the current time of day: only on
offsets, dates and clock changes, which is what lets whole pages be cached (pages.cache).
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from django.core.cache import cache

from places.models import City
from places.weekends import weekend_for
from zones import timemath
from zones.timemath import format_offset_short, offset_minutes, zone

# Facts from the data tables last changed on this date (see docs/data-log.md). Pages use the
# later of this and their zones' last clock change as "Updated" and dateModified.
DATA_UPDATED = date(2026, 12, 4)

WORK_START, WORK_END = 9 * 60, 17 * 60  # the default working day, as in the planner
HUBS = ["london", "new-york", "dubai", "singapore", "tokyo", "sydney"]  # five are shown
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


# --------------------------------------------------------------------- formatting


def fmt_clock(minutes: int) -> str:
    """Minutes after midnight -> '9:00 am', '12:30 pm', '12:00 am'."""
    minutes %= 1440
    h, m = divmod(minutes, 60)
    return f"{h % 12 or 12}:{m:02d} {'am' if h < 12 else 'pm'}"


def fmt_time(dt: datetime) -> str:
    return fmt_clock(dt.hour * 60 + dt.minute)


def fmt_date(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def fmt_day(d: date) -> str:
    return f"{d:%A} {d.day} {d:%B %Y}"


def duration(minutes: int) -> str:
    """270 -> '4 hours 30 minutes', 60 -> '1 hour', 45 -> '45 minutes', 0 -> '0 hours'."""
    minutes = abs(minutes)
    h, m = divmod(minutes, 60)
    parts = []
    if h or not m:
        parts.append(f"{h} hour{'s' if h != 1 else ''}")
    if m:
        parts.append(f"{m} minutes")
    return " ".join(parts)


def relation(gap: int) -> str:
    """How far one place is from another: '5 hours ahead of', '3 hours behind'."""
    if gap == 0:
        return "on the same time as"
    return f"{duration(gap)} {'ahead of' if gap > 0 else 'behind'}"


def join_words(words: list[str]) -> str:
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def day_list(days) -> str:
    """(5, 6) -> 'Friday and Saturday'."""
    return join_words([DAY_NAMES[d - 1] for d in sorted(days)])


def day_range(days) -> str:
    """(5, 6) -> 'Friday–Saturday', (6, 7) -> 'Saturday–Sunday', (5,) -> 'Friday'."""
    days = sorted(days)
    if len(days) > 1 and days == list(range(days[0], days[-1] + 1)):
        return f"{DAY_NAMES[days[0] - 1]}–{DAY_NAMES[days[-1] - 1]}"
    return day_list(days)


# -------------------------------------------------------------------- zone names


@dataclass(frozen=True)
class ZoneName:
    offset: int
    abbr: str = ""
    name: str = ""

    @property
    def utc(self) -> str:
        return format_offset_short(self.offset)

    @property
    def short(self) -> str:
        """'PKT (UTC+5)', or 'UTC+3' for a zone without a common abbreviation."""
        return f"{self.abbr} ({self.utc})" if self.abbr else self.utc

    @property
    def inner(self) -> str:
        """'PKT, UTC+5', for use inside brackets; 'UTC+3' without an abbreviation."""
        return f"{self.abbr}, {self.utc}" if self.abbr else self.utc

    @property
    def full(self) -> str:
        """'Pakistan Standard Time (PKT, UTC+5)': zones named both ways, as AEO asks."""
        if self.abbr and self.name:
            return f"{self.name} ({self.abbr}, {self.utc})"
        return self.short


def _abbreviations() -> list[dict]:
    from places.search import search_version
    from zones.models import ZoneAbbreviation

    key = f"abbr-rows:{search_version()}"
    rows = cache.get(key)
    if rows is None:
        rows = list(
            ZoneAbbreviation.objects.values(
                "abbr", "name", "kind", "utc_offset_minutes", "zone", "is_primary"
            )
        )
        cache.set(key, rows, 24 * 3600)
    return rows


def zone_name(tz: str, instant: datetime) -> ZoneName:
    """The name of the time a zone keeps at an instant, from data/abbreviations.csv.

    First a meaning listed for this very zone and offset (Asia/Dubai +4 -> GST); then the
    abbreviation tzdata prints, if it is a word and listed with that offset (Europe/Paris
    prints CET). Otherwise no name, only the offset: names are never invented.
    """
    offset = offset_minutes(tz, instant)
    rows = [r for r in _abbreviations() if r["utc_offset_minutes"] == offset]
    for r in rows:
        if r["zone"] == tz and r["kind"] in ("standard", "daylight", "fixed"):
            return ZoneName(offset, r["abbr"], r["name"])
    printed = instant.astimezone(zone(tz)).tzname() or ""
    if printed.isalpha():
        matches = sorted(
            (r for r in rows if r["abbr"] == printed), key=lambda r: not r["is_primary"]
        )
        if matches:
            return ZoneName(offset, printed, matches[0]["name"])
        return ZoneName(offset, printed, "")
    return ZoneName(offset)


# ------------------------------------------------------------------- clock changes


@dataclass(frozen=True)
class Change:
    instant: datetime  # UTC
    tz: str
    before: ZoneName
    after: ZoneName

    @property
    def forward(self) -> bool:
        return self.after.offset > self.before.offset

    @property
    def amount(self) -> str:
        return duration(self.after.offset - self.before.offset)

    @property
    def local_date(self) -> date:
        return self.instant.astimezone(zone(self.tz)).date()

    @property
    def wall_clock(self) -> str:
        """The local time at which the clocks change, read before the change: '2:00 am'."""
        before = self.instant + timedelta(minutes=self.before.offset)
        return fmt_time(before.replace(tzinfo=None))

    @property
    def sentence(self) -> str:
        direction = "forward" if self.forward else "back"
        return (
            f"On {fmt_day(self.local_date)} at {self.wall_clock}, clocks go {direction} "
            f"{self.amount}, from {self.before.short} to {self.after.short}."
        )


def changes(tz: str, start: datetime, days: int = 366) -> list[Change]:
    out = []
    for t in timemath.transitions_between(tz, start, start + timedelta(days=days)):
        out.append(
            Change(
                t.instant,
                tz,
                zone_name(tz, t.instant - timedelta(seconds=1)),
                zone_name(tz, t.instant),
            )
        )
    return out


def last_change_date(tz: str, now: datetime) -> date | None:
    past = timemath.transitions_between(tz, now - timedelta(days=366), now)
    return past[-1].instant.astimezone(zone(tz)).date() if past else None


def updated_on(zones_shown, now: datetime, published: datetime | None = None) -> date:
    """'Updated' and dateModified: the last data change, the last clock change in a zone
    the page shows, or the day it was published, whichever is latest."""
    dates = [DATA_UPDATED] + [d for tz in set(zones_shown) if (d := last_change_date(tz, now))]
    if published:
        dates.append(published.date())
    return max(dates)


def expires_at(zones_shown, now: datetime, local_midnight_of: str | None = None) -> datetime:
    """When a page's facts next change: a clock change in a zone it shows, or local midnight
    in the zone whose 'today' it uses, or 24 hours."""
    times = [now + timedelta(hours=24)]
    for tz in set(zones_shown):
        nxt = timemath.next_transition(tz, now, horizon_days=2)
        if nxt:
            times.append(nxt.instant)
    if local_midnight_of:
        local = now.astimezone(zone(local_midnight_of))
        midnight = datetime.combine(
            local.date() + timedelta(days=1), time(), zone(local_midnight_of)
        )
        times.append(midnight.astimezone(UTC))
    return min(times)


# ----------------------------------------------------------------- working hours


@dataclass(frozen=True)
class Overlap:
    """Shared working hours (9:00 to 17:00 local, weekdays) between two places today."""

    minutes: int
    start_a: int = 0  # minutes after midnight, in A's local time
    start_b: int = 0
    a_name: str = ""
    b_name: str = ""

    @property
    def end_a(self) -> int:
        return self.start_a + self.minutes

    @property
    def end_b(self) -> int:
        return self.start_b + self.minutes

    @property
    def window_a(self) -> str:
        return f"{fmt_clock(self.start_a)} to {fmt_clock(self.end_a)}"

    @property
    def window_b(self) -> str:
        return f"{fmt_clock(self.start_b)} to {fmt_clock(self.end_b)}"

    @property
    def length_text(self) -> str:
        return duration(self.minutes) if self.minutes else "None"

    @property
    def sentence(self) -> str:
        if not self.minutes:
            return (
                f"Working hours (9:00 am to 5:00 pm) in {self.a_name} and {self.b_name} "
                "do not overlap."
            )
        return (
            f"Working hours overlap for {duration(self.minutes)}: {self.window_a} in "
            f"{self.a_name}, which is {self.window_b} in {self.b_name}."
        )


def overlap(off_a: int, off_b: int, a_name: str = "", b_name: str = "") -> Overlap:
    a = (WORK_START - off_a, WORK_END - off_a)  # in UTC minutes
    best = (0, 0)
    for shift in (-1440, 0, 1440):
        b = (WORK_START - off_b + shift, WORK_END - off_b + shift)
        start, end = max(a[0], b[0]), min(a[1], b[1])
        if end - start > best[0]:
            best = (end - start, start)
    minutes, start_utc = best
    if not minutes:
        return Overlap(0, a_name=a_name, b_name=b_name)
    return Overlap(minutes, (start_utc + off_a) % 1440, (start_utc + off_b) % 1440, a_name, b_name)


def weekend_sentence(a_name: str, a_days, b_name: str, b_days) -> str:
    if set(a_days) == set(b_days):
        return f"{a_name} and {b_name} share the same weekend: {day_list(a_days)}."
    only_a = [d for d in range(1, 8) if d in a_days and d not in b_days]
    only_b = [d for d in range(1, 8) if d in b_days and d not in a_days]
    shared_work = [d for d in range(1, 8) if d not in a_days and d not in b_days]
    parts = [
        f"The weekend in {a_name} is {day_list(a_days)}; in {b_name} it is {day_list(b_days)}."
    ]
    if only_a:
        parts.append(f"{day_list(only_a)} is a working day in {b_name} only.")
    if only_b:
        parts.append(f"{day_list(only_b)} is a working day in {a_name} only.")
    parts.append(f"Both work on {day_range(shared_work)}." if shared_work else "")
    return " ".join(p for p in parts if p)


# ------------------------------------------------------------------- sunrise


@dataclass(frozen=True)
class Sun:
    sunrise: str = ""
    sunset: str = ""
    note: str = ""  # polar day or night


def sun_times(city: City, day: date) -> Sun:
    from astral import Observer
    from astral.sun import sun

    observer = Observer(latitude=float(city.latitude), longitude=float(city.longitude))
    try:
        s = sun(observer, date=day, tzinfo=zone(city.timezone))
    except ValueError as exc:  # the sun does not rise or does not set that day
        up = "above" in str(exc)
        return Sun(note="The sun does not set today." if up else "The sun does not rise today.")
    return Sun(fmt_time(s["sunrise"]), fmt_time(s["sunset"]))


# --------------------------------------------------------------------- city facts


@dataclass
class QA:
    question: str
    answer: str


@dataclass
class CityFacts:
    city: City
    place: str  # "Karachi, Pakistan"
    today: date
    now_name: ZoneName
    upcoming: list[Change]
    sun: Sun
    weekend: tuple[int, ...]
    hub_overlaps: list[tuple[City, Overlap]]
    answer: str = ""
    qa: list[QA] = field(default_factory=list)
    title: str = ""
    description: str = ""

    @property
    def weekend_text(self) -> str:
        return day_list(self.weekend)

    @property
    def observes_dst(self) -> bool:
        return bool(self.upcoming)

    @property
    def next_change(self) -> Change | None:
        return self.upcoming[0] if self.upcoming else None


def place_name(city: City) -> str:
    return f"{city.name}, {city.country.name}"


def hubs_for(city: City) -> list[City]:
    by_slug = {
        c.slug: c for c in City.objects.filter(slug__in=HUBS).select_related("country", "region")
    }
    return [by_slug[s] for s in HUBS if s in by_slug and s != city.slug][:5]


def city_facts(city: City, now: datetime) -> CityFacts:
    tz = city.timezone
    today = now.astimezone(zone(tz)).date()
    now_name = zone_name(tz, now)
    upcoming = changes(tz, now)
    hubs = hubs_for(city)
    f = CityFacts(
        city=city,
        place=place_name(city),
        today=today,
        now_name=now_name,
        upcoming=upcoming,
        sun=sun_times(city, today),
        weekend=weekend_for(city),
        hub_overlaps=[
            (
                hub,
                overlap(
                    offset_minutes(tz, now),
                    offset_minutes(hub.timezone, now),
                    city.name,
                    hub.name,
                ),
            )
            for hub in hubs
        ],
    )
    name = city.name
    nxt = f.next_change
    if nxt:
        f.answer = (
            f"{name} is on {now_name.full} now. On {fmt_date(nxt.local_date)} clocks go "
            f"{'forward' if nxt.forward else 'back'} {nxt.amount} to {nxt.after.short}."
        )
        dst = (
            f"Yes. {nxt.sentence} "
            + (
                f"They change back on {fmt_date(upcoming[1].local_date)}."
                if len(upcoming) > 1
                else ""
            )
        ).strip()
    else:
        f.answer = f"{name} is on {now_name.full} all year; there is no daylight saving time."
        dst = f"No. {name} keeps {now_name.short} all year, with no clock changes."

    f.qa = [
        QA(
            f"What time zone is {name} in?",
            f"{name} uses the IANA time zone {tz}, which is on {now_name.full} now.",
        ),
        QA(f"Does {name} observe daylight saving time?", dst),
        QA(
            f"What are the weekend days in {name}?",
            f"The usual weekend in {name} is {day_list(f.weekend)}.",
        ),
    ]
    if f.sun.sunrise:
        f.qa.append(
            QA(
                f"What time is sunrise in {name} today?",
                f"On {fmt_day(today)} the sun rises at {f.sun.sunrise} and sets at "
                f"{f.sun.sunset} local time.",
            )
        )
    with_overlap = [(h, o) for h, o in f.hub_overlaps if o.minutes]
    if with_overlap:
        hub, o = with_overlap[0]
        f.qa.append(QA(f"When can {name} and {hub.name} both meet in working hours?", o.sentence))

    f.title = f"Time in {name}, {city.country.name}: {now_name.short}" + (
        f", clocks change {fmt_date(nxt.local_date)}" if nxt else ", no daylight saving"
    )
    f.description = (
        f.answer
        + f" Weekend: {day_range(f.weekend)}."
        + (f" Sunrise {f.sun.sunrise}, sunset {f.sun.sunset} today." if f.sun.sunrise else "")
    )
    return f


# ---------------------------------------------------------------- city-pair facts


@dataclass
class TableRow:
    a: str
    b: str
    b_day: str  # "", "next day", "previous day"
    office: str  # "Both", "Karachi only", "London only", ""


@dataclass
class PairFacts:
    a: City
    b: City
    today: date
    a_name: ZoneName
    b_name: ZoneName
    gap: int  # how far B is ahead of A, in minutes (negative: behind)
    later: list[tuple[Change, int]]  # each side's next clock change, and the gap after it
    table: list[TableRow]
    overlap: Overlap
    weekend_a: tuple[int, ...]
    weekend_b: tuple[int, ...]
    weekend: str = ""
    answer: str = ""
    qa: list[QA] = field(default_factory=list)
    title: str = ""
    description: str = ""

    @property
    def gap_text(self) -> str:
        return relation(self.gap)

    @property
    def later_sentences(self) -> list[str]:
        out = []
        for ch, g in self.later:
            place = self.a.name if ch.tz == self.a.timezone else self.b.name
            out.append(
                f"On {fmt_date(ch.local_date)} {place}'s clocks go "
                f"{'forward' if ch.forward else 'back'} {ch.amount}; then {self.b.name} is "
                f"{relation(g)} {self.a.name}."
            )
        return out


def _office(a_local: int, b_local: int, a_name: str, b_name: str) -> str:
    def at_work(m):
        return m % 1440 >= WORK_START and m % 1440 + 60 <= WORK_END

    a_in, b_in = at_work(a_local), at_work(b_local)
    if a_in and b_in:
        return "Both"
    return f"{a_name} only" if a_in else f"{b_name} only" if b_in else ""


def conversion_table(tz_a: str, tz_b: str, day: date, a_name: str, b_name: str) -> list[TableRow]:
    """24 rows, one per hour of a day in A's local time, with B's time beside it."""
    rows = []
    for h in range(24):
        instant = timemath.to_utc(tz_a, datetime.combine(day, time(h)))
        a_local = instant.astimezone(zone(tz_a))
        b_local = instant.astimezone(zone(tz_b))
        shift = (b_local.date() - a_local.date()).days
        rows.append(
            TableRow(
                fmt_time(a_local),
                fmt_time(b_local),
                "next day" if shift > 0 else "previous day" if shift < 0 else "",
                _office(
                    a_local.hour * 60 + a_local.minute,
                    b_local.hour * 60 + b_local.minute,
                    a_name,
                    b_name,
                ),
            )
        )
    return rows


def pair_facts(a: City, b: City, now: datetime) -> PairFacts:
    ta, tb = a.timezone, b.timezone
    gap = timemath.gap_minutes(ta, tb, now)
    later = []
    for tz in dict.fromkeys([ta, tb]):
        found = changes(tz, now)
        if found:
            ch = found[0]
            later.append((ch, timemath.gap_minutes(ta, tb, ch.instant)))
    later.sort(key=lambda x: x[0].instant)
    today = now.astimezone(zone(ta)).date()
    wa, wb = weekend_for(a), weekend_for(b)
    f = PairFacts(
        a=a,
        b=b,
        today=today,
        a_name=zone_name(ta, now),
        b_name=zone_name(tb, now),
        gap=gap,
        later=later,
        table=conversion_table(ta, tb, today, a.name, b.name),
        overlap=overlap(offset_minutes(ta, now), offset_minutes(tb, now), a.name, b.name),
        weekend_a=wa,
        weekend_b=wb,
        weekend=weekend_sentence(a.name, wa, b.name, wb),
    )

    # "Karachi is 5 hours ahead of London now; from 28 March 2027 the gap is 4 hours."
    a_vs_b = -gap  # A relative to B
    answer = f"{a.name} is {relation(a_vs_b)} {b.name} now"
    changed = [(ch, g) for ch, g in later if g != gap]
    if changed:
        ch, g = changed[0]
        answer += (
            f"; from {fmt_date(ch.local_date)} {a.name} is {relation(-g)} {b.name}"
            if (g > 0) != (gap > 0) or g == 0 or gap == 0
            else f"; from {fmt_date(ch.local_date)} the gap is {duration(g)}"
        )
    f.answer = answer + "."
    nine = f.table[9]
    f.qa = [
        QA(
            f"What time is it in {b.name} when it is 9:00 am in {a.name}?",
            f"When it is 9:00 am in {a.name}, it is {nine.b}"
            f"{' the ' + nine.b_day if nine.b_day else ''} in {b.name}.",
        ),
        QA(
            f"What is the time difference between {a.name} and {b.name}?",
            f"{b.name} is {relation(gap)} {a.name}: {f.b_name.short} against {f.a_name.short}.",
        ),
    ]
    if later:
        f.qa.append(
            QA("Does the time difference change during the year?", " ".join(f.later_sentences))
        )
    else:
        f.qa.append(
            QA(
                "Does the time difference change during the year?",
                f"No. Neither {a.name} nor {b.name} changes its clocks in the next "
                "12 months, so the gap stays the same.",
            )
        )
    f.qa.append(
        QA(
            f"What is the best time for a meeting between {a.name} and {b.name}?",
            f.overlap.sentence,
        )
    )
    f.qa.append(QA(f"Do {a.name} and {b.name} have the same weekend?", f.weekend))

    sign = "ahead" if gap > 0 else "behind"
    f.title = (
        f"{a.name} to {b.name} time: {b.name} is {duration(gap)} {sign}"
        if gap
        else f"{a.name} to {b.name} time: the same time"
    )
    f.description = f"{f.answer} 9:00 am in {a.name} is {nine.b} in {b.name}. {f.overlap.sentence}"
    return f


# ---------------------------------------------------------------- zone-pair facts


@dataclass
class Meaning:
    abbr: str
    label: str  # "AST (UTC−4) – Atlantic"
    name: str  # "Atlantic Standard Time"
    kind: str
    offset: int  # fixed offset, or the zone's offset now for a generic meaning
    zone: str
    used_in: str
    in_use: str = ""  # sentence: whether its zone keeps it now
    row: str = ""  # its row in the meeting planner: "tz-pst", "tz-ast-atlantic"

    @property
    def utc(self) -> str:
        return format_offset_short(self.offset)

    @property
    def short(self) -> str:
        return f"{self.abbr} ({self.utc})"


@dataclass
class ZoneConversion:
    a: Meaning
    b: Meaning
    gap: int  # how far B is ahead of A
    table: list[TableRow]

    @property
    def sentence(self) -> str:
        return (
            f"{self.a.abbr} ({self.a.name}, {format_offset_short(self.a.offset)}) is "
            f"{relation(-self.gap)} {self.b.abbr} ({self.b.name}, "
            f"{format_offset_short(self.b.offset)}), so 9:00 am {self.a.abbr} is "
            f"{self.table[9].b}{' the ' + self.table[9].b_day if self.table[9].b_day else ''} "
            f"{self.b.abbr}."
        )


@dataclass
class ZonePairFacts:
    a_abbr: str
    b_abbr: str
    conversions: list[ZoneConversion]
    others_a: list  # other meanings of A, for the disambiguation block
    others_b: list
    shared_a: bool
    shared_b: bool
    zones: list[str]
    answer: str = ""
    qa: list[QA] = field(default_factory=list)
    title: str = ""
    description: str = ""

    @property
    def meanings(self) -> list[Meaning]:
        seen = {}
        for side in ("a", "b"):
            for c in self.conversions:
                m = getattr(c, side)
                seen.setdefault((m.abbr, m.name), m)
        return list(seen.values())

    @property
    def disambiguation(self) -> list[str]:
        notes = []
        for abbr, others, shared in (
            (self.a_abbr, self.others_a, self.shared_a),
            (self.b_abbr, self.others_b, self.shared_b),
        ):
            chosen = [m for m in self.meanings if m.abbr == abbr]
            if shared:
                notes.append(
                    f"{abbr} has {len(chosen)} equally common meanings, so this page converts "
                    f"each: {join_words([m.label for m in chosen])}."
                )
            elif others:
                notes.append(
                    f"{abbr} can mean more than one zone. This page uses {chosen[0].name} "
                    f"({chosen[0].utc}). {abbr} can also mean "
                    + join_words([_other_label(o) for o in others])
                    + "."
                )
        return notes


def _other_label(o) -> str:
    if o.utc_offset_minutes is None:
        return o.name
    return f"{o.name} ({format_offset_short(o.utc_offset_minutes)})"


def _meanings(slug: str, now: datetime):
    from places.search import _zone_city
    from zones.models import ZoneAbbreviation
    from zones.rows import row_slug

    rows = list(ZoneAbbreviation.objects.filter(slug=slug).order_by("utc_offset_minutes"))
    primary = [r for r in rows if r.is_primary]
    chosen = primary or [r for r in rows if r.is_shared]
    others = [r for r in rows if r not in chosen]
    out = []
    for r in chosen:
        offset = (
            r.utc_offset_minutes
            if r.utc_offset_minutes is not None
            else offset_minutes(r.zone, now)
        )
        m = Meaning(r.abbr, r.label, r.name, r.kind, offset, r.zone, r.used_in, row=row_slug(r))
        current = zone_name(r.zone, now)
        city = _zone_city(r.zone)
        where = city.name if city else r.zone
        if r.kind == "generic":
            m.in_use = f"{r.abbr} follows {where}'s clocks: it is {current.short} now."
        elif r.kind == "fixed":
            m.in_use = f"{r.abbr} never changes."
        elif current.offset == r.utc_offset_minutes:
            m.in_use = f"Yes: {where} keeps {r.abbr} now."
        else:
            back = next(
                (c for c in changes(r.zone, now) if c.after.offset == r.utc_offset_minutes),
                None,
            )
            m.in_use = f"Not right now: {where} is on {current.short}" + (
                f" until {fmt_date(back.local_date)}." if back else "."
            )
        out.append(m)
    return out, others, bool(chosen) and not primary


def _fixed_table(a: Meaning, b: Meaning) -> list[TableRow]:
    rows = []
    for h in range(24):
        b_minutes = h * 60 + (b.offset - a.offset)
        shift = b_minutes // 1440
        rows.append(
            TableRow(
                fmt_clock(h * 60),
                fmt_clock(b_minutes),
                "next day" if shift > 0 else "previous day" if shift < 0 else "",
                "",
            )
        )
    return rows


def zone_pair_facts(pair, now: datetime) -> ZonePairFacts:
    ma, others_a, shared_a = _meanings(pair.from_slug, now)
    mb, others_b, shared_b = _meanings(pair.to_slug, now)
    conversions = [
        ZoneConversion(a, b, b.offset - a.offset, _fixed_table(a, b)) for a in ma for b in mb
    ]
    a_abbr = ma[0].abbr if ma else pair.from_slug.upper()
    b_abbr = mb[0].abbr if mb else pair.to_slug.upper()
    f = ZonePairFacts(
        a_abbr,
        b_abbr,
        conversions,
        others_a,
        others_b,
        shared_a,
        shared_b,
        zones=sorted({m.zone for m in ma + mb}),
    )
    f.answer = " ".join(c.sentence for c in conversions)
    first = conversions[0]
    f.qa = [
        QA(
            f"What is 9 am {a_abbr} in {b_abbr}?",
            " ".join(
                f"9:00 am {c.a.label if shared_a else c.a.abbr} is {c.table[9].b}"
                f"{' the ' + c.table[9].b_day if c.table[9].b_day else ''} "
                f"{c.b.label if shared_b else c.b.abbr}."
                for c in conversions
            ),
        ),
        QA(
            f"How many hours apart are {a_abbr} and {b_abbr}?",
            " ".join(
                f"{c.b.label if shared_b else c.b.abbr} is {relation(c.gap)} "
                f"{c.a.label if shared_a else c.a.abbr}."
                for c in conversions
            ),
        ),
    ]
    for m in {m.abbr + m.name: m for m in ma + mb}.values():
        f.qa.append(QA(f"Is {m.abbr} ({m.name}) in use right now?", m.in_use))
    for abbr, others, shared, chosen in (
        (a_abbr, others_a, shared_a, ma),
        (b_abbr, others_b, shared_b, mb),
    ):
        if shared:
            f.qa.append(
                QA(
                    f"What does {abbr} stand for?",
                    f"{abbr} has {len(chosen)} common meanings: "
                    + join_words([m.label for m in chosen])
                    + ". This page converts each of them.",
                )
            )
        elif others:
            f.qa.append(
                QA(
                    f"Which {abbr} does this page use?",
                    f"{chosen[0].name} ({chosen[0].utc}). {abbr} can also mean "
                    + join_words([_other_label(o) for o in others])
                    + ".",
                )
            )

    f.title = (
        f"{a_abbr} to {b_abbr}: 9:00 am {a_abbr} is {first.table[9].b} {b_abbr}"
        if len(conversions) == 1
        else f"{a_abbr} to {b_abbr} time: every meaning of {a_abbr if shared_a else b_abbr}"
    )
    f.description = f.answer
    return f
