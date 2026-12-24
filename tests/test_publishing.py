"""sync_pages and release_wave."""

import io
from unittest import mock

import pytest
from django.core.management import CommandError, call_command
from django.test import override_settings

from pages.models import Page
from pages.publishing import (
    Clocks,
    plan_holds,
    plan_wave,
    published_holds,
    read_wave,
    sync_pages,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def no_list(monkeypatch, tmp_path):
    """The next wave has no approved list, so it goes by priority."""
    for module in ("pages.publishing", "pages.management.commands.release_wave"):
        monkeypatch.setattr(f"{module}.wave_file", lambda wave: tmp_path / f"wave{wave}.csv")


def test_sync_pages_is_idempotent_and_never_unpublishes():
    published = set(Page.objects.filter(published=True).values_list("pk", flat=True))
    total = Page.objects.count()

    result = sync_pages()

    assert result.created == 0
    assert result.total == total
    assert set(Page.objects.filter(published=True).values_list("pk", flat=True)) == published


def test_wave_1_is_the_approved_list():
    released = set(Page.objects.filter(wave=1).values_list("kind", "key"))
    wanted = {(row["type"], row["key"]) for row in read_wave(1)}
    held = set(Page.objects.filter(held=True).values_list("kind", "key"))
    published = set(Page.objects.filter(published=True).values_list("kind", "key"))
    assert released <= wanted
    assert held <= released  # held pages keep their wave for history
    assert published == released - held
    assert ("static", "home") in published and ("city", "london") in published
    assert not Page.objects.filter(published=True).exclude(wave=1).exists()


# seo.md fixes 1 and 2: the wave-1 pair pages that stay, and the city pairs that repeat a page
# that stays, worked out from data/wave1.csv, data/top_cities.csv, data/weekends.csv and the
# tz data. Every other wave-1 pair page is the reverse of one that stays.
WAVE1_KEPT_CITY_PAIRS = {
    "/london-to-new-york/",
    "/london-to-dubai/",
    "/new-york-to-dubai/",
    "/london-to-los-angeles/",
    "/new-york-to-los-angeles/",
    "/london-to-tokyo/",
    "/new-york-to-tokyo/",
    "/los-angeles-to-tokyo/",
    "/london-to-sydney/",
    "/new-york-to-sydney/",
    "/los-angeles-to-sydney/",
    "/london-to-karachi/",
    "/new-york-to-karachi/",
    "/dubai-to-karachi/",
    "/london-to-mumbai/",
    "/new-york-to-mumbai/",
    "/dubai-to-delhi/",
    "/london-to-singapore/",
    "/london-to-paris/",
    "/london-to-chicago/",
    "/new-york-to-chicago/",
    "/karachi-to-riyadh/",
    "/delhi-to-riyadh/",
    "/san-francisco-to-bengaluru/",
    "/new-york-to-manila/",
    "/dubai-to-manila/",
    "/london-to-dhaka/",
}
WAVE1_KEPT_ZONE_PAIRS = {
    "/pst-to-ist/",
    "/est-to-ist/",
    "/cst-to-ist/",
    "/gmt-to-ist/",
    "/utc-to-ist/",
    "/est-to-pst/",
    "/cst-to-est/",
    "/cst-to-pst/",
    "/est-to-gmt/",
    "/pst-to-gmt/",
    "/est-to-utc/",
    "/pst-to-utc/",
    "/est-to-cet/",
    "/gmt-to-pkt/",
    "/gst-to-pkt/",
}
WAVE1_TWINS = {
    "/london-to-delhi/": "/london-to-mumbai/",
    "/delhi-to-london/": "/london-to-mumbai/",
    "/new-york-to-delhi/": "/new-york-to-mumbai/",
    "/delhi-to-new-york/": "/new-york-to-mumbai/",
    "/london-to-lahore/": "/london-to-karachi/",
    "/lahore-to-london/": "/london-to-karachi/",
    "/dubai-to-lahore/": "/dubai-to-karachi/",
    "/lahore-to-dubai/": "/dubai-to-karachi/",
    "/london-to-san-francisco/": "/london-to-los-angeles/",
    "/san-francisco-to-london/": "/london-to-los-angeles/",
    "/london-to-toronto/": "/london-to-new-york/",
    "/toronto-to-london/": "/london-to-new-york/",
    "/delhi-to-toronto/": "/new-york-to-mumbai/",
    "/toronto-to-delhi/": "/new-york-to-mumbai/",
    "/london-to-hong-kong/": "/london-to-singapore/",
    "/hong-kong-to-london/": "/london-to-singapore/",
}


def _mirror(path):
    a, b = path.strip("/").split("-to-")
    return f"/{b}-to-{a}/"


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
    for kept in WAVE1_KEPT_CITY_PAIRS | WAVE1_KEPT_ZONE_PAIRS:
        assert f"  {_mirror(kept)}  reverse of {kept}\n" in text
    assert (
        "Would hold 58 pages: 27 city_pair (reverse), 16 city_pair (same-zone twin), "
        "15 zone_pair (reverse)." in text
    )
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
    held = list(Page.objects.filter(held=True).values_list("path", flat=True))
    assert len(held) == 58
    for path in held:
        assert f"{path}<" not in text and f'"{path}"' not in text and f"{path})" not in text


def test_zones_with_other_names_can_keep_the_same_time():
    clocks = Clocks()
    assert clocks.keeps_same_time("America/Toronto", "America/New_York")
    assert clocks.keeps_same_time("Asia/Hong_Kong", "Asia/Singapore")
    assert clocks.keeps_same_time("Europe/Berlin", "Europe/Paris")
    assert not clocks.keeps_same_time("Europe/London", "Europe/Paris")
    # The same offset in winter is not enough: London changes its clocks, Abidjan never does.
    assert not clocks.keeps_same_time("Europe/London", "Africa/Abidjan")
    assert not clocks.keeps_same_time("Asia/Karachi", "Asia/Kolkata")


def test_the_next_wave_never_repeats_a_live_page(no_list):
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
        holds = published_holds()
    # Only reverses: one direction of each of the 35 city pairs and 15 zone pairs.
    assert {h.reason for h in holds} == {Page.HELD_REVERSE}
    assert len(holds) == 50
    assert all(h.page.path == _mirror(h.instead.path) for h in holds)


def test_one_direction_of_each_wave_1_pair_stays():
    live = Page.objects.live()
    assert set(live.filter(kind=Page.CITY_PAIR).values_list("path", flat=True)) == (
        WAVE1_KEPT_CITY_PAIRS
    )
    assert set(live.filter(kind=Page.ZONE_PAIR).values_list("path", flat=True)) == (
        WAVE1_KEPT_ZONE_PAIRS
    )
    assert Page.objects.filter(held=True).count() == 58
    assert live.count() == 89  # 7 static, 40 cities, 27 city pairs, 15 zone pairs


def test_every_page_type_has_a_page_per_candidate():
    kinds = set(Page.objects.values_list("kind", flat=True))
    assert kinds == {Page.STATIC, Page.CITY, Page.CITY_PAIR, Page.ZONE_PAIR}


def test_next_wave_takes_the_next_pages_by_priority_and_pings_indexnow(no_list):
    # Passing over pages that repeat a live page or an earlier one (a pair's second direction).
    queue = list(
        Page.objects.filter(published=False, held=False)
        .exclude(kind=Page.STATIC)
        .select_related("city", "city_b", "zone_pair")
        .order_by("priority")
    )
    live = Page.objects.live().select_related("city", "city_b", "zone_pair")
    passed_over = {h.page.pk for h in plan_holds(queue, live)}
    expected = [p for p in queue if p.pk not in passed_over][:5]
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


def test_wave_2_list_is_well_formed():
    rows = read_wave(2)
    assert [r["type"] for r in rows] == ["city"] * 10 + ["city_pair"] * 14 + ["zone_pair"] * 6
    assert len({r["key"] for r in rows}) == 30
    for r in rows:
        assert r["url"] == (f"/time/{r['key']}/" if r["type"] == "city" else f"/{r['key']}/")


def test_wave_2_publishes_its_approved_list_in_order():
    # The sample database may lack a listed page; it is reported, not replaced by another.
    wanted = [r["url"] for r in read_wave(2)]
    plan = plan_wave()
    assert plan.wave == 2
    assert plan.skipped == []
    assert [p.path for p in plan.pages] == [
        u for u in wanted if Page.objects.filter(path=u).exists()
    ]
    assert len(plan.pages) + len(plan.missing) == 30
    call_command("release_wave", stdout=io.StringIO())
    assert set(Page.objects.filter(wave=2, published=True).values_list("path", flat=True)) == {
        p.path for p in plan.pages
    }


def test_size_is_refused_when_the_wave_has_a_list():
    before = Page.objects.filter(published=True).count()
    with pytest.raises(CommandError, match="wave2.csv"):
        call_command("release_wave", size=5, stdout=io.StringIO())
    assert Page.objects.filter(published=True).count() == before


def test_a_listed_page_that_repeats_a_live_page_is_passed_over(monkeypatch, tmp_path):
    listed = tmp_path / "wave2.csv"
    listed.write_text(
        "type,key,url,reason,volume\n"
        "city_pair,new-york-to-singapore,/new-york-to-singapore/,,\n"  # twin of a live page
        "city_pair,tokyo-to-sydney,/tokyo-to-sydney/,,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("pages.publishing.wave_file", lambda wave: listed)
    plan = plan_wave()
    assert [p.path for p in plan.pages] == ["/tokyo-to-sydney/"]
    assert [h.page.path for h in plan.skipped] == ["/new-york-to-singapore/"]


def test_release_wave_without_a_key_does_not_ping(no_list):
    with mock.patch("pages.management.commands.release_wave.indexnow_ping") as ping:
        call_command("release_wave", size=2, stdout=io.StringIO())
    ping.assert_not_called()


@pytest.mark.parametrize("domain", ["example.com", "www.example.com"])
def test_release_wave_on_the_placeholder_domain_does_not_ping(domain, no_list):
    with (
        override_settings(INDEXNOW_KEY="abc123", SITE_DOMAIN=domain),
        mock.patch("pages.management.commands.release_wave.indexnow_ping") as ping,
    ):
        call_command("release_wave", size=2, stdout=io.StringIO())
    ping.assert_not_called()


def test_dry_run_publishes_nothing(no_list):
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
