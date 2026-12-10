"""sync_pages and release_wave."""

import io
from unittest import mock

import pytest
from django.core.management import call_command
from django.test import override_settings

from pages.models import Page
from pages.publishing import (
    Clocks,
    plan_holds,
    plan_wave,
    published_holds,
    read_wave1,
    sync_pages,
)

pytestmark = pytest.mark.django_db


def test_sync_pages_is_idempotent_and_never_unpublishes():
    published = set(Page.objects.filter(published=True).values_list("pk", flat=True))
    total = Page.objects.count()

    result = sync_pages()

    assert result.created == 0
    assert result.total == total
    assert set(Page.objects.filter(published=True).values_list("pk", flat=True)) == published


def test_wave_1_is_the_approved_list():
    released = set(Page.objects.filter(wave=1).values_list("kind", "key"))
    wanted = {(row["type"], row["key"]) for row in read_wave1()}
    held = set(Page.objects.filter(held=True).values_list("kind", "key"))
    published = set(Page.objects.filter(published=True).values_list("kind", "key"))
    assert released <= wanted
    assert held <= released  # held pages keep their wave for history
    assert published == released - held
    assert ("static", "home") in published and ("city", "london") in published
    assert not Page.objects.filter(published=True).exclude(wave=1).exists()


# Fix 1 (seo.md): the wave-1 city pairs that repeat another wave-1 pair, worked out from
# data/wave1.csv, data/top_cities.csv, data/weekends.csv and the tz data.
WAVE1_TWINS = {
    "/london-to-delhi/": "/london-to-mumbai/",
    "/delhi-to-london/": "/mumbai-to-london/",
    "/new-york-to-delhi/": "/new-york-to-mumbai/",
    "/delhi-to-new-york/": "/mumbai-to-new-york/",
    "/london-to-lahore/": "/london-to-karachi/",
    "/lahore-to-london/": "/karachi-to-london/",
    "/dubai-to-lahore/": "/dubai-to-karachi/",
    "/lahore-to-dubai/": "/karachi-to-dubai/",
    "/london-to-san-francisco/": "/london-to-los-angeles/",
    "/san-francisco-to-london/": "/los-angeles-to-london/",
    "/london-to-toronto/": "/london-to-new-york/",
    "/toronto-to-london/": "/new-york-to-london/",
    "/delhi-to-toronto/": "/mumbai-to-new-york/",
    "/toronto-to-delhi/": "/new-york-to-mumbai/",
    "/london-to-hong-kong/": "/london-to-singapore/",
    "/hong-kong-to-london/": "/singapore-to-london/",
}


def _unhold_all():
    Page.objects.filter(held=True).update(held=False, held_reason="", published=True)


def test_the_wave_1_twins_are_held():
    twins = Page.objects.filter(held_reason=Page.HELD_TWIN)
    assert set(twins.values_list("path", flat=True)) == set(WAVE1_TWINS)
    assert not twins.filter(published=True).exists()
    # The page each one repeats stays live.
    assert Page.objects.live().filter(path__in=set(WAVE1_TWINS.values())).count() == len(
        set(WAVE1_TWINS.values())
    )


def test_hold_pages_lists_each_twin_and_what_it_repeats():
    _unhold_all()
    out = io.StringIO()
    call_command("hold_pages", dry_run=True, stdout=out)
    text = out.getvalue()
    for twin, kept in WAVE1_TWINS.items():
        assert f"  {twin}  same-zone twin of {kept}\n" in text
    assert "Would hold 16 pages: 16 city_pair (same-zone twin)." in text
    assert not Page.objects.filter(held=True).exists()  # a dry run changes nothing


def test_hold_pages_keeps_history_clears_the_cache_and_runs_once(
    django_capture_on_commit_callbacks,
):
    _unhold_all()
    before = {p.path: (p.wave, p.published_at) for p in Page.objects.filter(path__in=WAVE1_TWINS)}
    with (
        mock.patch("pages.publishing.bump_pages_version") as bump,
        django_capture_on_commit_callbacks(execute=True),
    ):
        call_command("hold_pages", stdout=io.StringIO())
    bump.assert_called_once()
    after = {p.path: (p.wave, p.published_at) for p in Page.objects.filter(path__in=WAVE1_TWINS)}
    assert after == before

    out = io.StringIO()
    call_command("hold_pages", stdout=out)
    assert out.getvalue() == "Nothing to hold.\n"


def test_a_held_page_is_never_live(client):
    Page.objects.filter(path="/london-to-delhi/").update(published=True)  # held stays True
    page = Page.objects.get(path="/london-to-delhi/")
    assert not page.is_live
    assert not Page.objects.live().filter(pk=page.pk).exists()
    assert client.get("/london-to-delhi/").status_code == 404
    assert client.get("/london-to-mumbai/").status_code == 200


@pytest.mark.parametrize("url", ["/sitemaps/city-pairs-1.xml", "/", "/llms.txt"])
def test_held_pages_are_not_listed_or_linked(client, url):
    text = client.get(url).content.decode()
    assert "/london-to-mumbai/" in text
    for twin in WAVE1_TWINS:
        assert f"{twin}<" not in text and f'"{twin}"' not in text and f"{twin})" not in text


def test_zones_with_other_names_can_keep_the_same_time():
    clocks = Clocks()
    assert clocks.keeps_same_time("America/Toronto", "America/New_York")
    assert clocks.keeps_same_time("Asia/Hong_Kong", "Asia/Singapore")
    assert clocks.keeps_same_time("Europe/Berlin", "Europe/Paris")
    assert not clocks.keeps_same_time("Europe/London", "Europe/Paris")
    # The same offset in winter is not enough: London changes its clocks, Abidjan never does.
    assert not clocks.keeps_same_time("Europe/London", "Africa/Abidjan")
    assert not clocks.keeps_same_time("Asia/Karachi", "Asia/Kolkata")


def test_the_next_wave_never_repeats_a_live_page():
    plan = plan_wave(2000)
    paths = {p.path for p in plan.pages}
    assert not any(p.held for p in plan.pages)
    # /new-york-to-singapore/ outranks the live /new-york-to-manila/, but repeats it.
    assert "/new-york-to-singapore/" not in paths
    assert any(h.page.path == "/new-york-to-singapore/" for h in plan.skipped)
    # Nothing in the wave repeats a live page or another page of the wave.
    live = Page.objects.live().filter(kind__in=Page.PAIR_KINDS).select_related("city", "city_b")
    assert plan_holds(plan.pages, live) == []


def test_twins_can_be_switched_off():
    _unhold_all()
    with override_settings(HOLD_SAME_ZONE_TWINS=False):
        assert published_holds() == []


def test_every_page_type_has_a_page_per_candidate():
    kinds = set(Page.objects.values_list("kind", flat=True))
    assert kinds == {Page.STATIC, Page.CITY, Page.CITY_PAIR, Page.ZONE_PAIR}


def test_next_wave_takes_the_next_pages_by_priority_and_pings_indexnow():
    expected = list(
        Page.objects.filter(published=False).exclude(kind=Page.STATIC).order_by("priority")[:5]
    )
    out = io.StringIO()
    with (
        override_settings(INDEXNOW_KEY="abc123", SITE_DOMAIN="time.test"),
        mock.patch(
            "pages.management.commands.release_wave.indexnow_ping", return_value=200
        ) as ping,
    ):
        call_command("release_wave", size=5, stdout=out)

    wave2 = list(Page.objects.filter(wave=2).order_by("priority"))
    assert wave2 == expected
    assert all(p.published and p.published_at for p in wave2)
    ping.assert_called_once_with([f"https://time.test{p.path}" for p in expected])
    assert "Wave 2: published 5 pages" in out.getvalue()


def test_release_wave_without_a_key_does_not_ping():
    with mock.patch("pages.management.commands.release_wave.indexnow_ping") as ping:
        call_command("release_wave", size=2, stdout=io.StringIO())
    ping.assert_not_called()


@pytest.mark.parametrize("domain", ["example.com", "www.example.com"])
def test_release_wave_on_the_placeholder_domain_does_not_ping(domain):
    with (
        override_settings(INDEXNOW_KEY="abc123", SITE_DOMAIN=domain),
        mock.patch("pages.management.commands.release_wave.indexnow_ping") as ping,
    ):
        call_command("release_wave", size=2, stdout=io.StringIO())
    ping.assert_not_called()


def test_dry_run_publishes_nothing():
    before = Page.objects.filter(published=True).count()
    call_command("release_wave", size=3, dry_run=True, stdout=io.StringIO())
    assert Page.objects.filter(published=True).count() == before
    assert plan_wave(3).wave == 2


def test_indexnow_ping_sends_the_key_and_urls():
    from pages import publishing

    with (
        override_settings(INDEXNOW_KEY="abc123", SITE_DOMAIN="time.test"),
        mock.patch("urllib.request.urlopen") as urlopen,
    ):
        urlopen.return_value.__enter__.return_value.status = 202
        status = publishing.indexnow_ping(["https://time.test/time/london/"])

    request = urlopen.call_args.args[0]
    assert status == 202
    assert request.full_url == "https://api.indexnow.org/indexnow"
    assert b'"key": "abc123"' in request.data
    assert b'"keyLocation": "https://time.test/abc123.txt"' in request.data
