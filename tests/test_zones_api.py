"""/api/zones/: the offsets and clock changes the planner draws from."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from zones import timemath

CASES = json.loads((Path(__file__).parent / "fixtures" / "time_cases.json").read_text("utf-8"))


def get(client, **params):
    return client.get("/api/zones/", params)


def ms(text):
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() * 1000)


def test_offsets_and_transitions(client):
    response = get(
        client, tz="America/New_York,Asia/Karachi", **{"from": "2026-12-01"}, to="2028-01-01"
    )

    assert response.status_code == 200
    assert response["X-Robots-Tag"] == "noindex"
    assert "max-age=86400" in response["Cache-Control"]
    data = response.json()
    assert data["tzdata"] == timemath.tzdata_version()
    assert data["from"] == ms("2026-12-01T00:00:00Z")
    ny = data["zones"]["America/New_York"]
    assert ny["offset"] == -300
    assert [(t["at"], t["before"], t["after"]) for t in ny["transitions"]] == [
        ("2027-03-14T07:00:00Z", -300, -240),
        ("2027-11-07T06:00:00Z", -240, -300),
    ]
    assert ny["transitions"][0]["t"] == ms("2027-03-14T07:00:00Z")
    assert data["zones"]["Asia/Karachi"] == {"offset": 300, "transitions": []}


@pytest.mark.parametrize("case", CASES["next_transition"], ids=lambda c: c["note"])
def test_agrees_with_the_shared_fixture(client, case):
    after = datetime.fromisoformat(case["after"].replace("Z", "+00:00"))
    data = get(client, tz=case["zone"], **{"from": after.date().isoformat()}, to="2028-02-01")
    later = [
        t for t in data.json()["zones"][case["zone"]]["transitions"] if t["t"] > ms(case["after"])
    ]
    if case["instant"] is None:
        assert later == []
    else:
        assert later[0]["at"] == case["instant"]


def test_server_uses_the_pinned_tzdata_package():
    # zoneinfo prefers the system's zone files unless PYTHONTZPATH is empty; the Dockerfile
    # and CI empty it so the version pinned in requirements/base.txt decides.
    import zoneinfo

    assert zoneinfo.TZPATH == ()


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"tz": "Mars/Olympus", "from": "2026-12-01", "to": "2027-01-01"},
        {"tz": "Asia/Karachi", "from": "2026-12-01"},
        {"tz": "Asia/Karachi", "from": "2027-01-01", "to": "2026-12-01"},
        {"tz": "Asia/Karachi", "from": "2026-01-01", "to": "2029-01-01"},  # over 800 days
        {"tz": "Asia/Karachi", "from": "1900-01-01", "to": "1900-02-01"},
        {
            "tz": ",".join(sorted(timemath.zone_names())[:25]),
            "from": "2026-12-01",
            "to": "2027-01-01",
        },
    ],
)
def test_bad_requests(client, params):
    response = client.get("/api/zones/", params)
    assert response.status_code == 400
    assert "error" in response.json()


def test_year_transitions_are_cached():
    timemath.year_transitions("Europe/London", 2027)
    from django.core.cache import cache

    key = f"zone-year:{timemath.tzdata_version()}:Europe/London:2027"
    assert [t.instant for t in cache.get(key)] == [
        datetime(2027, 3, 28, 1, tzinfo=UTC),
        datetime(2027, 10, 31, 1, tzinfo=UTC),
    ]
