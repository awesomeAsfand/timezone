"""The server's time maths against the shared fixture (the planner's JS runs the same file)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from zones import timemath

CASES = json.loads((Path(__file__).parent / "fixtures" / "time_cases.json").read_text("utf-8"))


def instant(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@pytest.mark.parametrize("case", CASES["utc_to_local"], ids=lambda c: c["note"])
def test_utc_to_local(case):
    result = timemath.local_time(case["zone"], instant(case["instant"]))

    assert result.local == datetime.fromisoformat(case["local"])
    assert timemath.format_offset(result.offset_minutes) == case["offset"]
    assert result.weekday == case["weekday"]


@pytest.mark.parametrize("case", CASES["local_to_utc"], ids=lambda c: c["note"])
def test_local_to_utc(case):
    local = datetime.fromisoformat(case["local"])

    assert timemath.to_utc(case["zone"], local) == instant(case["instant"])
    assert timemath.is_skipped(case["zone"], local) is (case["kind"] == "skipped")
    assert timemath.is_repeated(case["zone"], local) is (case["kind"] == "repeated")


@pytest.mark.parametrize("case", CASES["next_transition"], ids=lambda c: c["note"])
def test_next_transition(case):
    found = timemath.next_transition(case["zone"], instant(case["after"]))

    if case["instant"] is None:
        assert found is None
        return
    assert found.instant == instant(case["instant"])
    assert timemath.format_offset(found.offset_before) == case["offset_before"]
    assert timemath.format_offset(found.offset_after) == case["offset_after"]


def test_transitions_over_a_year():
    year = timemath.transitions(
        "America/New_York",
        datetime(2027, 1, 1, tzinfo=UTC),
        datetime(2028, 1, 1, tzinfo=UTC),
    )
    assert [t.instant for t in year] == [
        datetime(2027, 3, 14, 7, tzinfo=UTC),
        datetime(2027, 11, 7, 6, tzinfo=UTC),
    ]
    assert [t.change_minutes for t in year] == [60, -60]


@pytest.mark.parametrize(
    ("minutes", "full", "short"),
    [
        (330, "+05:30", "UTC+5:30"),
        (-210, "-03:30", "UTC−3:30"),
        (0, "+00:00", "UTC+0"),
        (-300, "-05:00", "UTC−5"),
        (345, "+05:45", "UTC+5:45"),
    ],
)
def test_format_offset(minutes, full, short):
    assert timemath.format_offset(minutes) == full
    assert timemath.format_offset_short(minutes) == short


def test_gap_changes_when_one_side_changes_clocks():
    # Karachi is 5 hours ahead of London in winter and 4 hours ahead from 28 March 2027.
    assert (
        timemath.gap_minutes("Europe/London", "Asia/Karachi", instant("2027-03-01T12:00:00Z"))
        == 300
    )
    assert (
        timemath.gap_minutes("Europe/London", "Asia/Karachi", instant("2027-04-01T12:00:00Z"))
        == 240
    )


def test_naive_instants_are_rejected():
    with pytest.raises(ValueError):
        timemath.offset_minutes("Asia/Karachi", datetime(2027, 1, 1))
    with pytest.raises(ValueError):
        timemath.to_utc("Asia/Karachi", datetime(2027, 1, 1, tzinfo=UTC))
