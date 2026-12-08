"""Slot links (/meeting/), calendar files (/ics/), the widget and its embed, GA4 consent."""

import json
import re
from datetime import UTC, datetime

import pytest
from django.core.cache import cache
from django.test import override_settings

from pages import share
from pages.models import Page

pytestmark = pytest.mark.django_db

ICS = "/ics/?start=2026-12-07T09:00Z&end=2026-12-07T10:00Z&title=Team%20sync&c=karachi,london"
MEETING = "/meeting/?c=karachi,london,new-york&d=2026-12-07&t=09:00Z&len=60"


# ------------------------------------------------------------------------ .ics


def test_ics_file_is_a_valid_calendar_with_every_city_time(client):
    response = client.get(ICS)

    assert response.status_code == 200
    assert response["Content-Type"] == "text/calendar; charset=utf-8"
    assert response["Content-Disposition"] == 'attachment; filename="team-sync.ics"'
    assert response["X-Robots-Tag"] == "noindex"
    text = response.content.decode()
    assert text.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n")
    assert text.endswith("END:VEVENT\r\nEND:VCALENDAR\r\n")
    assert "\n" not in text.replace("\r\n", "")
    unfolded = text.replace("\r\n ", "")
    assert "DTSTART:20261207T090000Z\r\n" in unfolded
    assert "DTEND:20261207T100000Z\r\n" in unfolded
    assert "SUMMARY:Team sync\r\n" in unfolded
    assert "Karachi: Monday 7 December\\, 2:00 pm – 3:00 pm" in unfolded
    assert "London: Monday 7 December\\, 9:00 am – 10:00 am" in unfolded
    assert re.search(r"^UID:[0-9a-f-]{36}@www\.example\.com\r$", unfolded, re.M)
    assert "URL:https://www.example.com/meeting/?c=karachi,london&d=2026-12-07&t=09:00Z&len=60" in (
        unfolded
    )


def test_ics_lines_are_folded_at_75_octets_without_splitting_characters():
    slot = share.Slot(
        [],
        datetime(2026, 12, 7, 9, tzinfo=UTC),
        datetime(2026, 12, 7, 10, tzinfo=UTC),
        "Réunion – " * 10,
    )
    text = share.ics(slot)
    for line in text.split("\r\n"):
        assert len(line.encode()) <= 75
    assert "SUMMARY:" + share._escape(slot.title) in text.replace("\r\n ", "")


def test_ics_escapes_text():
    assert share._escape("a,b;c\\d\ne") == "a\\,b\\;c\\\\d\\ne"


def test_ics_title_is_cleaned_and_capped(client):
    long = "x" * 300
    text = client.get(ICS.replace("Team%20sync", long + "%0A%07")).content.decode()
    assert "SUMMARY:" + "x" * 100 + "\r\n" in text.replace("\r\n ", "")
    text = client.get(ICS.replace("&title=Team%20sync", "")).content.decode()
    assert "SUMMARY:Meeting\r\n" in text


@pytest.mark.parametrize(
    "query",
    [
        "start=bad&end=2026-12-07T10:00Z",
        "start=2026-12-07T10:00Z&end=2026-12-07T09:00Z",  # ends before it starts
        "start=2026-12-07T09:00Z&end=2026-12-08T09:01Z",  # longer than a day
        "start=1999-12-07T09:00Z&end=1999-12-07T10:00Z",
        "start=2026-02-30T09:00Z&end=2026-02-30T10:00Z",
        "start=2026-12-07T09:00&end=2026-12-07T10:00",  # not marked as UTC
    ],
)
def test_ics_rejects_bad_input(client, query):
    response = client.get(f"/ics/?{query}")
    assert response.status_code == 400
    assert response["X-Robots-Tag"] == "noindex"


def test_ics_ignores_unknown_cities(client):
    text = client.get(ICS.replace("karachi,london", "karachi,atlantis")).content.decode()
    assert "Karachi:" in text and "atlantis" not in text.lower().replace("\r\n ", "")


# ------------------------------------------------------------------ slot links


def test_slot_link_page_is_noindex_with_canonical_to_the_planner(client):
    response = client.get(MEETING)

    assert response.status_code == 200
    assert response["X-Robots-Tag"] == "noindex"
    html = response.content.decode()
    assert '<meta name="robots" content="noindex, follow">' in html
    assert '<link rel="canonical" href="https://www.example.com/">' in html
    assert "The meeting starts at 09:00 UTC on Monday 7 December 2026 and lasts 1 hour." in html
    for line in [
        "Karachi: Monday 7 December, 2:00 pm – 3:00 pm",
        "London: Monday 7 December, 9:00 am – 10:00 am",
        "New York City: Monday 7 December, 4:00 am – 5:00 am",
    ]:
        assert line in html
    preload = json.loads(
        html.split('id="planner-preload" type="application/json">')[1].split("<")[0]
    )
    slot = json.loads(html.split('id="planner-slot" type="application/json">')[1].split("<")[0])
    assert preload == ["karachi", "london", "new-york"]
    assert slot == {
        "start": int(datetime(2026, 12, 7, 9, tzinfo=UTC).timestamp() * 1000),
        "minutes": 60,
    }
    assert "rounded out to whole hours" not in html


def test_slot_link_not_on_whole_hours_says_the_planner_rounds_it(client):
    html = client.get(MEETING.replace("len=60", "len=90")).content.decode()
    assert "lasts 1 hour 30 minutes" in html
    assert "rounded out to whole hours" in html


def test_slot_link_ending_the_next_day_says_so(client):
    html = client.get("/meeting/?c=new-york&d=2026-12-08&t=04:00Z&len=120").content.decode()
    assert "New York City: Monday 7 December, 11:00 pm – 1:00 am (Tuesday 8 December)" in html


@pytest.mark.parametrize(
    "query",
    [
        "c=atlantis&d=2026-12-07&t=09:00Z",
        "c=karachi&d=2026-12-32&t=09:00Z",
        "c=karachi&d=2026-12-07&t=9am",
        "c=karachi&d=2026-12-07&t=09:00Z&len=5",
        "c=karachi&d=2026-12-07&t=09:00Z&len=abc",
    ],
)
def test_bad_slot_links_explain_themselves(client, query):
    response = client.get(f"/meeting/?{query}")
    assert response.status_code == 400
    assert response["X-Robots-Tag"] == "noindex"
    assert "This meeting link does not work" in response.content.decode()


def test_slot_link_path_round_trips():
    slot = share.parse_slot_link(
        {"c": "karachi,london", "d": "2026-12-07", "t": "09:00Z", "len": "45"}
    )
    assert slot.path == "/meeting/?c=karachi,london&d=2026-12-07&t=09:00Z&len=45"


# ---------------------------------------------------------------------- widget


def test_embed_can_be_framed_by_any_site_and_is_noindex(client):
    response = client.get("/embed/clock/?c=karachi,london&fmt=24&theme=dark")

    assert response.status_code == 200
    assert "X-Frame-Options" not in response
    csp = response["Content-Security-Policy"]
    assert "frame-ancestors *" in csp and "default-src 'self'" in csp
    assert response["X-Robots-Tag"] == "noindex"
    html = response.content.decode()
    assert 'class="theme-dark"' in html
    assert html.count('data-fmt="24"') == 2
    assert "Powered by" in html and 'href="https://www.example.com/"' in html


def test_other_pages_cannot_be_framed(client):
    assert client.get("/widget/")["X-Frame-Options"] == "DENY"


def test_embed_options_have_safe_defaults_and_limits(client):
    html = client.get("/embed/clock/").content.decode()
    assert html.count("data-clock") == 3  # London, New York, Tokyo
    many = "london,new-york,tokyo,dubai,karachi,sydney,singapore,paris"
    html = client.get(f"/embed/clock/?c={many}&fmt=7&theme=pink").content.decode()
    assert html.count("data-clock") == 6
    assert 'data-fmt="12"' in html and 'class="theme-auto"' in html
    assert client.get("/embed/clock/?c=atlantis").status_code == 404


@override_settings(GA4_MEASUREMENT_ID="G-TEST1234")
def test_embed_never_loads_analytics(client):
    html = client.get("/embed/clock/?c=karachi").content.decode()
    assert "consent" not in html and "googletagmanager" not in html and "G-TEST1234" not in html


def test_embed_contains_no_current_time(client, monkeypatch):
    from pages import views

    pages = []
    for minute in (0, 9):
        cache.clear()
        monkeypatch.setattr(views, "now", lambda m=minute: datetime(2026, 12, 4, 10, m, tzinfo=UTC))
        monkeypatch.setattr(
            "pages.extras.now", lambda m=minute: datetime(2026, 12, 4, 10, m, tzinfo=UTC)
        )
        pages.append(client.get("/embed/clock/?c=karachi").content)
    assert pages[0] == pages[1]


def test_widget_page_shows_code_for_the_preview(client):
    html = client.get("/widget/").content.decode()
    assert (
        "&lt;iframe src=&quot;https://www.example.com/embed/clock/?c=london,new-york,tokyo&amp;fmt=12"
        "&amp;theme=auto&quot; title=&quot;World clock&quot; width=&quot;320&quot; "
        "height=&quot;188&quot;"
    ) in html
    assert 'src="/embed/clock/?c=london,new-york,tokyo&amp;fmt=12&amp;theme=auto"' in html


def test_only_registered_static_pages_are_live():
    Page.objects.create(kind=Page.STATIC, key="future", path="/future/", published=True)
    assert not Page.objects.live().filter(key="future").exists()


# --------------------------------------------------------------------- consent


def test_without_a_measurement_id_there_is_no_analytics_or_banner(client):
    html = client.get("/").content.decode()
    assert "consent.js" not in html and 'id="consent"' not in html
    assert "Cookie settings" not in html
    assert "runs no analytics and sets no cookies" in client.get("/privacy/").content.decode()


@override_settings(GA4_MEASUREMENT_ID="G-TEST1234")
def test_with_a_measurement_id_the_banner_and_privacy_details_appear(client):
    html = client.get("/").content.decode()
    assert 'data-ga="G-TEST1234"' in html
    assert re.search(r'<div id="consent"[^>]*hidden>', html)
    assert ">Accept</button>" in html and ">Reject</button>" in html
    assert 'id="consent-open"' in html
    assert "googletagmanager" not in html  # only consent.js requests it, after Accept
    privacy = client.get("/privacy/").content.decode()
    assert "<code>_ga</code>" in privacy and "tools.google.com/dlpage/gaoptout" in privacy
