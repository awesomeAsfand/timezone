"""sync_pages and release_wave."""

import io
from unittest import mock

import pytest
from django.core.management import call_command
from django.test import override_settings

from pages.models import Page
from pages.publishing import plan_wave, read_wave1, sync_pages

pytestmark = pytest.mark.django_db


def test_sync_pages_is_idempotent_and_never_unpublishes():
    published = set(Page.objects.filter(published=True).values_list("pk", flat=True))
    total = Page.objects.count()

    result = sync_pages()

    assert result.created == 0
    assert result.total == total
    assert set(Page.objects.filter(published=True).values_list("pk", flat=True)) == published


def test_wave_1_is_the_approved_list():
    published = set(Page.objects.filter(wave=1).values_list("kind", "key"))
    wanted = {(row["type"], row["key"]) for row in read_wave1()}
    assert published <= wanted
    assert ("static", "home") in published and ("city", "london") in published
    assert not Page.objects.filter(published=True).exclude(wave=1).exists()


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
