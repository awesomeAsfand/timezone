"""Time zone abbreviations as planner rows (zones/rows.py)."""

from datetime import UTC, datetime

import pytest

from pages import share
from places.search import abbreviation_hits, cities_by_slug
from zones import timemath
from zones.rows import fixed_zone, zone_rows

pytestmark = pytest.mark.django_db
WINTER = datetime(2026, 12, 4, tzinfo=UTC)


@pytest.mark.parametrize(
    "offset,preferred,zone",
    [
        (0, "Europe/London", "Etc/GMT"),
        (-480, "America/Los_Angeles", "Etc/GMT+8"),  # Etc signs are reversed
        (180, "Asia/Riyadh", "Etc/GMT-3"),
        (330, "Asia/Kolkata", "Asia/Kolkata"),
        (570, "Australia/Adelaide", "Australia/Darwin"),  # Adelaide changes clocks
        (-210, "America/St_Johns", "UTC-03:30"),  # no IANA zone stays at −3:30 all year
    ],
)
def test_fixed_zone(offset, preferred, zone):
    assert fixed_zone(offset, preferred, WINTER) == zone


def test_fixed_offsets_work_like_zones():
    assert timemath.offset_minutes("UTC-03:30", WINTER) == -210
    assert timemath.transitions_between("UTC-03:30", WINTER, WINTER.replace(year=2028)) == []
    assert timemath.is_known("UTC+05:45") and not timemath.is_known("UTC+05:10")
    assert not timemath.is_known("UTC+15:00") and not timemath.is_known("Mars/Base")


def test_nst_is_a_row_at_a_plain_fixed_offset(client):
    row = zone_rows()["tz-nst"]
    assert (row["name"], row["timezone"]) == ("NST", "UTC-03:30")
    data = client.get("/api/zones/?tz=UTC-03:30&from=2026-12-01&to=2026-12-03").json()
    assert data["zones"]["UTC-03:30"] == {"offset": -210, "transitions": []}


def test_search_offers_the_zone_first_then_its_city():
    hits = abbreviation_hits("pst")
    assert [(h["slug"], h["name"], h["timezone"]) for h in hits] == [
        ("tz-pst", "PST", "Etc/GMT+8"),
        ("los-angeles", "Los Angeles", "America/Los_Angeles"),
    ]
    assert hits[0]["via"] == "Time zone · Pacific Standard Time, always UTC−8"
    assert hits[1]["via"] == "City · on PST (UTC−8) part of the year"


def test_shared_abbreviations_give_a_row_per_meaning():
    names = [h["name"] for h in abbreviation_hits("ast") if h.get("kind") == "zone"]
    assert names == ["AST (Atlantic)", "AST (Arabia)"]


def test_generic_abbreviation_follows_clock_changes():
    row = zone_rows()["tz-et"]
    assert row["timezone"] == "America/New_York"
    assert row["country"] == "Eastern Time, follows clock changes"


def test_only_primary_or_shared_meanings_become_rows():
    rows = zone_rows()
    assert "tz-ist" in rows and rows["tz-ist"]["timezone"] == "Asia/Kolkata"
    assert not any("israel" in s or "irish" in s for s in rows)


def test_lookup_and_slot_links_accept_zone_rows():
    assert [c["slug"] for c in cities_by_slug(["tz-pst", "karachi", "tz-nope"])] == [
        "tz-pst",
        "karachi",
    ]
    slot = share.parse_slot_link({"c": "tz-pst,karachi", "d": "2026-12-07", "t": "09:00Z"})
    assert slot.lines()[0] == "PST: Monday 7 December, 1:00 am – 2:00 am"


def test_utc_is_a_row(client):
    row = zone_rows()["tz-utc"]
    assert (row["name"], row["timezone"]) == ("UTC", "Etc/UTC")
    assert row["country"] == "Coordinated Universal Time, never changes"
