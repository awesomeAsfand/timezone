"""The numbers and sentences pages are built from."""

from datetime import UTC, date, datetime

import pytest

from pages import facts
from places.models import City
from zones.models import AbbreviationPair

pytestmark = pytest.mark.django_db

WINTER = datetime(2026, 12, 4, 12, tzinfo=UTC)


def city(slug):
    return City.objects.select_related("country", "region").get(slug=slug)


@pytest.mark.parametrize(
    "gap,text",
    [
        (300, "5 hours ahead of"),
        (-330, "5 hours 30 minutes behind"),
        (0, "on the same time as"),
        (45, "45 minutes ahead of"),
    ],
)
def test_relation(gap, text):
    assert facts.relation(gap) == text


def test_overlap_london_new_york_in_winter():
    o = facts.overlap(0, -300, "London", "New York")
    assert o.minutes == 180
    assert o.window_a == "2:00 pm to 5:00 pm"
    assert o.window_b == "9:00 am to 12:00 pm"


def test_overlap_none_between_new_york_and_sydney():
    o = facts.overlap(-300, 660, "New York", "Sydney")
    assert o.minutes == 0
    assert o.length_text == "None"
    assert "do not overlap" in o.sentence


def test_overlap_across_midnight_keeps_local_times_in_range():
    o = facts.overlap(330, -480, "Mumbai", "Los Angeles")
    assert 0 <= o.start_a < 1440 and 0 <= o.start_b < 1440


def test_weekend_sentence_names_the_working_days_that_differ():
    text = facts.weekend_sentence("Riyadh", [5, 6], "London", [6, 7])
    assert "Friday is a working day in London only." in text
    assert "Sunday is a working day in Riyadh only." in text
    assert "Both work on Monday–Thursday." in text


def test_city_facts_london_in_winter():
    f = facts.city_facts(city("london"), WINTER)
    assert f.answer.startswith("London is on Greenwich Mean Time (GMT, UTC+0) now.")
    assert "28 March 2027" in f.answer and "BST (UTC+1)" in f.answer
    assert f.title.startswith("Time in London, United Kingdom: GMT (UTC+0)")
    assert [c.local_date for c in f.upcoming] == [date(2027, 3, 28), date(2027, 10, 31)]
    assert f.sun.sunrise and f.sun.sunset
    assert 4 <= len(f.qa) <= 6


def test_city_facts_without_daylight_saving():
    f = facts.city_facts(city("karachi"), WINTER)
    assert not f.observes_dst
    assert "PKT (UTC+5)" in f.title


def test_pair_answer_gives_the_gap_now_and_after_the_next_change():
    f = facts.pair_facts(city("london"), city("new-york"), WINTER)
    assert f.gap == -300  # New York minus London
    assert f.answer == (
        "London is 5 hours ahead of New York City now; from 14 March 2027 the gap is 4 hours."
    )
    assert f.title == "London to New York City time: New York City is 5 hours behind"
    assert len(f.table) == 24
    nine = next(r for r in f.table if r.a == "9:00 am")
    assert nine.b == "4:00 am"
    assert f.overlap.minutes == 180


def test_pair_table_marks_the_next_day():
    f = facts.pair_facts(city("new-york"), city("tokyo"), WINTER)
    assert any(r.b_day for r in f.table)


def test_zone_pair_with_two_meanings_converts_both():
    pair = AbbreviationPair.objects.get(from_slug="ast", to_slug="ist")
    f = facts.zone_pair_facts(pair, WINTER)
    assert [c.a.name for c in f.conversions] == [
        "Atlantic Standard Time",
        "Arabia Standard Time",
    ]
    assert "9:00 am AST is 6:30 pm IST" in f.answer
    assert "9:00 am AST is 11:30 am IST" in f.answer
    assert [m.abbr for m in f.meanings] == ["AST", "AST", "IST"]
    assert any("2 equally common meanings" in n for n in f.disambiguation)
    assert any("Irish Standard Time" in n for n in f.disambiguation)


def test_updated_date_is_the_latest_data_or_clock_change():
    # Clocks in London last changed on 25 October 2026; the data was updated later.
    assert facts.updated_on(["Europe/London"], WINTER) == facts.DATA_UPDATED
    summer = datetime(2027, 4, 2, tzinfo=UTC)
    assert facts.updated_on(["Europe/London"], summer) == date(2027, 3, 28)


def test_cache_expires_at_the_next_clock_change():
    before = datetime(2027, 3, 27, 23, tzinfo=UTC)
    assert facts.expires_at(["Europe/London"], before) == datetime(2027, 3, 28, 1, tzinfo=UTC)


def test_cache_expires_at_local_midnight():
    t = datetime(2026, 12, 4, 12, tzinfo=UTC)
    assert facts.expires_at([], t, "Asia/Tokyo") == datetime(2026, 12, 4, 15, tzinfo=UTC)
