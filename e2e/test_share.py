"""Sharing a slot, slot links, the .ics download, the clock widget and GA4 consent in a real
browser."""

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from axe_playwright_python.sync_playwright import Axe
from django.core.cache import cache
from django.test import override_settings
from playwright.sync_api import expect

LIST = "karachi,london,new-york"

# Record analytics calls and keep share links from leaving the page.
CAPTURE = """
window.__events = [];
window.siteTrack = (name, params) => window.__events.push([name, params || {}]);
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[data-share]");
  if (a && a.dataset.share !== "ics") e.preventDefault();
}, true);
"""


def open_planner(page, cities=LIST):
    page.goto(f"/#{cities}")
    expect(page.locator("#planner")).to_have_attribute("data-ready", "true")


def share_hrefs(page):
    return {
        a.get_attribute("data-share"): a.get_attribute("href")
        for a in page.locator("#pl-share a[data-share]").all()
    }


def query(url):
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def test_every_share_action_builds_the_right_link(page, base_url, errors):
    open_planner(page)
    page.locator("#pl-title").fill("Team sync")
    links = share_hrefs(page)

    ics = query(links["ics"])
    assert ics["title"] == "Team sync" and ics["c"] == LIST
    start, end = ics["start"], ics["end"]  # 2026-12-07T09:00Z
    stamp = lambda s: s.replace("-", "").replace(":", "")[:-1] + "00Z"  # noqa: E731
    iso = lambda s: s[:-1] + ":00Z"  # noqa: E731

    google = query(links["google"])
    assert links["google"].startswith("https://calendar.google.com/calendar/render?")
    assert google["action"] == "TEMPLATE" and google["text"] == "Team sync"
    assert google["dates"] == f"{stamp(start)}/{stamp(end)}"
    body = google["details"]
    lines = body.split("\n")
    assert [line.split(":")[0] for line in lines[:3]] == ["Karachi", "London", "New York City"]
    slot_url = lines[-1].removeprefix("Every time zone: ")
    assert slot_url.startswith(f"{base_url}/meeting/?c={LIST}&d=")

    for key, host in [("outlook", "outlook.live.com"), ("outlook_work", "outlook.office.com")]:
        assert links[key].startswith(f"https://{host}/calendar/0/action/compose?")
        q = query(links[key])
        assert (q["rru"], q["subject"], q["body"]) == ("addevent", "Team sync", body)
        assert (q["startdt"], q["enddt"]) == (iso(start), iso(end))

    gmail = query(links["gmail"])
    assert links["gmail"].startswith("https://mail.google.com/mail/?view=cm&fs=1&")
    assert (gmail["su"], gmail["body"]) == ("Team sync", body)
    assert links["whatsapp"].startswith("https://wa.me/?text=")
    assert query(links["whatsapp"])["text"] == f"Team sync\n\n{body}"
    assert errors == []


def test_share_clicks_are_tracked_by_method(page):
    page.add_init_script(CAPTURE)
    open_planner(page)
    for method in ["google", "outlook_work", "gmail", "whatsapp"]:
        page.locator(f'#pl-share a[data-share="{method}"]').click()
    events = page.evaluate("window.__events")
    shares = [p["method"] for name, p in events if name == "share_clicked"]
    assert shares == ["google", "outlook_work", "gmail", "whatsapp"]
    calendar = [p["method"] for name, p in events if name == "calendar_link_clicked"]
    assert calendar == ["google", "outlook_work"]


def test_ics_download(page):
    page.add_init_script(CAPTURE)
    open_planner(page)
    page.locator("#pl-title").fill("Budget review")
    start = query(share_hrefs(page)["ics"])["start"]

    with page.expect_download() as info:
        page.locator('#pl-share a[data-share="ics"]').click()
    download = info.value
    assert download.suggested_filename == "budget-review.ics"
    # read_bytes: read_text turns CRLF into LF, so the folded lines would stay folded and a
    # name could be split across a fold, depending on the date and time of the run.
    text = Path(download.path()).read_bytes().decode("utf-8").replace("\r\n ", "")
    assert "SUMMARY:Budget review" in text
    assert f"DTSTART:{start.replace('-', '').replace(':', '')[:-1]}00Z" in text
    assert "Karachi:" in text and "New York City:" in text
    names = [name for name, _ in page.evaluate("window.__events")]
    assert "ics_downloaded" in names


def test_slot_link_reopens_the_same_cities_date_and_time(page, context, errors):
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    open_planner(page)
    page.locator("#pl-days button").nth(2).click()  # two days ahead
    # A slot in the day's last hour cannot grow, so pick 10:00 rather than keep the current hour.
    page.locator('#pl-grid .c[data-r="1"][data-i="10"]').click()
    page.locator("#pl-lp").click()  # two hours long
    title = page.locator("#pl-stitle").inner_text()
    times = page.locator("#pl-stab").inner_text()

    page.locator("#pl-link").click()
    expect(page.locator("#pl-shmsg")).to_have_text("Link to this slot copied.")
    link = page.evaluate("navigator.clipboard.readText()")
    assert re.search(
        r"/meeting/\?c=karachi,london,new-york&d=\d{4}-\d{2}-\d{2}&t=\d\d%3A\d\dZ&len=120$", link
    )

    page.goto(link)
    expect(page.locator("#planner")).to_have_attribute("data-ready", "true")
    expect(page.locator("#pl-stitle")).to_have_text(title)
    assert page.locator("#pl-stab").inner_text() == times
    expect(page.locator("#meeting-times li")).to_have_count(3)
    # The visitor's own list on the planner is not replaced by the shared one.
    assert page.evaluate("() => location.hash") == ""
    assert errors == []


def test_copy_times(page, context):
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    open_planner(page)
    page.locator("#pl-copy").click()
    expect(page.locator("#pl-shmsg")).to_have_text("Times copied.")
    text = page.evaluate("navigator.clipboard.readText()")
    assert text.startswith("Meeting\n\nKarachi: ")
    assert "\n\nEvery time zone: " in text


# ---------------------------------------------------------------------- widget


def test_widget_builder_updates_preview_and_code(page, context, errors):
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.add_init_script(CAPTURE)
    page.goto("/widget/")
    page.locator('[data-remove="tokyo"]').click()
    page.locator("#w-q").fill("karachi")
    page.locator("#w-q").press("Enter")
    page.locator("#w-results button").first.click()
    page.get_by_label("15:05").check()
    page.get_by_label("Dark").check()

    code = page.locator("#w-code").input_value()
    assert "/embed/clock/?c=london,new-york,karachi&fmt=24&theme=dark" in code
    assert 'height="188"' in code
    preview = page.frame_locator("#w-preview")
    expect(preview.locator("[data-clock]")).to_have_count(3)
    expect(preview.locator("[data-clock]").first).to_have_text(re.compile(r"^\d\d:\d\d \w{3}$"))

    page.locator("#w-copy").click()
    assert page.evaluate("navigator.clipboard.readText()") == code
    assert ["widget_code_copied", {"cities": 3}] in page.evaluate("window.__events")
    assert errors == []


def test_embed_shows_live_clocks(page, errors):
    page.goto("/embed/clock/?c=karachi,london")
    expect(page.locator("[data-clock]").first).to_have_text(
        re.compile(r"^\d{1,2}:\d\d [ap]m \w{3}$")
    )
    assert page.evaluate("document.cookie") == ""
    assert errors == []


# --------------------------------------------------------------------- consent


@pytest.fixture
def ga4(page):
    """GA4 configured, with Google's script stubbed and every request to it recorded."""
    requests = []

    def fulfil(route):
        requests.append(route.request.url)
        route.fulfill(status=200, content_type="text/javascript", body="")

    page.route("https://www.googletagmanager.com/**", fulfil)
    with override_settings(GA4_MEASUREMENT_ID="G-TEST1234"):
        cache.clear()
        yield requests
    cache.clear()


def test_consent_banner_blocks_ga4_until_accepted(page, ga4):
    page.goto("/")
    banner = page.locator("#consent")
    expect(banner).to_be_visible()
    page.wait_for_timeout(500)
    assert ga4 == []
    page.evaluate("window.siteTrack('city_added', {})")
    assert "city_added" not in json.dumps(page.evaluate("window.dataLayer.map((a) => [...a])"))

    page.locator("#consent-accept").click()
    expect(banner).to_be_hidden()
    page.wait_for_function("() => document.querySelector('script[src*=googletagmanager]')")
    page.wait_for_timeout(300)
    assert len(ga4) == 1 and "id=G-TEST1234" in ga4[0]
    consent = [a for a in page.evaluate("window.dataLayer.map((a) => [...a])") if a[0] == "consent"]
    assert consent[0][1] == "default" and consent[0][2]["analytics_storage"] == "denied"
    assert consent[-1][1] == "update" and consent[-1][2]["analytics_storage"] == "granted"

    page.reload()
    expect(banner).to_be_hidden()
    page.wait_for_timeout(300)
    assert len(ga4) == 2


def test_rejecting_keeps_ga4_away_and_cookie_settings_reopen_the_banner(page, ga4):
    page.goto("/")
    page.locator("#consent-reject").click()
    page.reload()
    expect(page.locator("#consent")).to_be_hidden()
    page.wait_for_timeout(300)
    assert ga4 == []

    page.locator("#consent-open").click()
    expect(page.locator("#consent")).to_be_visible()
    page.locator("#consent-accept").click()
    page.wait_for_timeout(300)
    assert len(ga4) == 1


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_consent_banner_accessibility(page, ga4, scheme):
    page.emulate_media(color_scheme=scheme)
    page.goto("/privacy/")
    expect(page.locator("#consent")).to_be_visible()
    results = Axe().run(page)
    assert results.violations_count == 0, results.generate_report()


# ------------------------------------------------------ accessibility and phones

PAGES = [
    f"/meeting/?c={LIST}&d=2026-12-07&t=09:00Z&len=60",
    "/widget/",
    "/embed/clock/?c=karachi,london,new-york",
]


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("url", PAGES)
def test_accessibility_scan(page, url, scheme):
    page.emulate_media(color_scheme=scheme)
    page.goto(url)
    if page.locator("#planner").count():
        expect(page.locator("#planner")).to_have_attribute("data-ready", "true")
    results = Axe().run(page)
    assert results.violations_count == 0, json.dumps(
        [
            {"id": v["id"], "nodes": [n["target"] for n in v["nodes"]][:5]}
            for v in results.response["violations"]
        ],
        indent=1,
    )


@pytest.mark.parametrize("url", PAGES[:2])
def test_no_horizontal_overflow_on_a_phone(page, url):
    page.set_viewport_size({"width": 375, "height": 800})
    page.goto(url)
    if page.locator("#planner").count():
        expect(page.locator("#planner")).to_have_attribute("data-ready", "true")
    assert page.evaluate("() => document.documentElement.scrollWidth") <= 375


def test_share_links_above_the_grid_match_the_panel(page):
    open_planner(page)
    page.locator("#pl-title").fill("Team sync")
    page.locator('#pl-grid .c[data-r="1"][data-i="14"]').click()

    top = {
        a.get_attribute("data-share"): a.get_attribute("href")
        for a in page.locator("#pl-topshare a[data-share]").all()
    }
    assert list(top) == ["google", "outlook", "outlook_work", "ics", "gmail", "whatsapp"]
    panel = share_hrefs(page)
    assert all(top[k] == panel[k] for k in top)
    assert "T09:00Z" in query(top["ics"])["start"]  # 14:00 in Karachi


def test_copy_buttons_above_the_grid(page, context, errors):
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    open_planner(page)
    top = page.locator("#pl-topshare")

    top.locator('[data-share="copy"]').click()
    expect(top.locator(".tsmsg")).to_have_text("Times copied.")
    assert page.evaluate("navigator.clipboard.readText()").startswith("Meeting\n\nKarachi: ")

    page.locator("#pl-copy").click()  # a message shows only beside the button used
    expect(page.locator("#pl-shmsg")).to_have_text("Times copied.")
    expect(top.locator(".tsmsg")).to_have_text("")

    top.locator('[data-share="slot_link"]').click()
    expect(top.locator(".tsmsg")).to_have_text("Link to this slot copied.")
    assert "/meeting/?c=karachi,london,new-york&" in page.evaluate("navigator.clipboard.readText()")
    assert errors == []
