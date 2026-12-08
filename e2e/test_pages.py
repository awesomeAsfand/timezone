"""City, pair and static pages in a real browser: live clocks, the embedded planner,
accessibility and phone layout."""

import json
import re

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import expect

PAGES = [
    "/time/london/",
    "/london-to-new-york/",
    "/pst-to-ist/",
    "/how-it-works/",
    "/about/",
    "/search/?q=lon",
    "/no-such-page/",
]
CLOCK = re.compile(r"^\d{1,2}:\d{2}:\d{2} [ap]m, \w+day \d{1,2} \w+$")


def test_city_page_clock_shows_the_city_time(page, errors):
    page.goto("/time/karachi/")
    clock = page.locator("[data-clock]").first
    expect(clock).to_have_text(CLOCK)
    # Karachi is UTC+5 all year: the clock must match the browser's UTC time plus 5 hours.
    hour = page.evaluate("() => (new Date().getUTCHours() + 5) % 24")
    shown = clock.inner_text()
    h12 = int(shown.split(":")[0])
    assert h12 % 12 == hour % 12
    assert ("pm" in shown) == (hour >= 12)
    assert errors == []


def test_pair_page_planner_leaves_the_saved_list_alone(page, errors):
    page.goto("/#tokyo,dubai")
    expect(page.locator("#planner")).to_have_attribute("data-ready", "true")

    page.goto("/london-to-new-york/")
    expect(page.locator("#planner")).to_have_attribute("data-ready", "true")
    expect(page.locator("#pl-grid .nm")).to_have_count(2)
    expect(page.locator("[data-clock]")).to_have_count(2)
    assert page.evaluate("() => location.hash") == ""
    saved = json.loads(page.evaluate("() => localStorage.getItem('planner.v1')"))
    assert saved["list"] == ["tokyo", "dubai"]
    assert errors == []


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


@pytest.mark.parametrize("url", PAGES)
def test_no_horizontal_overflow_on_a_phone(page, url):
    page.set_viewport_size({"width": 375, "height": 800})
    page.goto(url)
    if page.locator("#planner").count():
        expect(page.locator("#planner")).to_have_attribute("data-ready", "true")

    wide = page.evaluate("() => document.documentElement.scrollWidth")
    assert wide <= 375


def test_theme_toggle_overrides_the_system_setting(page, errors):
    page.emulate_media(color_scheme="light")
    page.goto("/#london,tokyo")
    expect(page.locator("#planner")).to_have_attribute("data-ready", "true")
    light = page.locator('#theme-toggle [data-theme-set="light"]')
    dark = page.locator('#theme-toggle [data-theme-set="dark"]')
    expect(light).to_have_attribute("aria-pressed", "true")  # follows the system at first

    def colours():
        return page.evaluate(
            """() => [document.body, document.querySelector('#planner .card')]
              .map((el) => getComputedStyle(el).backgroundColor)"""
        )

    before = colours()
    dark.click()
    expect(dark).to_have_attribute("aria-pressed", "true")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    after = colours()
    assert after[0] != before[0] and after[1] != before[1]  # the site and the planner

    page.reload()  # the choice is kept
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(dark).to_have_attribute("aria-pressed", "true")
    assert colours() == after

    light.click()  # and light wins over a dark system setting
    page.emulate_media(color_scheme="dark")
    assert colours() == before
    assert errors == []


def test_zone_pair_page_shows_the_planner_with_its_zones(page, errors):
    page.goto("/pst-to-ist/")
    expect(page.locator("#planner")).to_have_attribute("data-ready", "true")
    expect(page.locator("#pl-grid .nm b")).to_have_text(["PST", "IST"])
    expect(page.locator("#pl-grid [role=gridcell]")).to_have_count(2 * 24)
    expect(page.locator("#pl-grid .nm .pill").nth(1)).to_have_text("+13:30h")
    results = Axe().run(page)
    assert results.violations_count == 0, results.generate_report()
    assert errors == []


def test_home_link_groups_open_when_chosen(page, errors):
    page.goto("/")
    link = page.locator('a[href="/london-to-new-york/"]')
    expect(link).to_be_hidden()
    page.get_by_text("Time differences between cities").click()
    expect(link).to_be_visible()
    expect(link).to_have_accessible_name("London to New York City time")
    assert errors == []


@pytest.mark.parametrize(
    "url",
    [
        "/",
        "/time/london/",
        "/london-to-new-york/",
        "/pst-to-ist/",
        "/widget/",
        "/embed/clock/?c=london,tokyo",
        "/meeting/?c=karachi,london&d=2026-12-07&t=09:00Z&len=60",
    ],
)
def test_content_security_policy_blocks_nothing_the_site_uses(page, url):
    """The policy (core.middleware) must not stop any script, style or request the pages
    make themselves: the planner, clocks, widget builder and theme switch."""
    page.add_init_script(
        "window.__csp = []; document.addEventListener('securitypolicyviolation',"
        " (e) => window.__csp.push(`${e.violatedDirective} ${e.blockedURI}`));"
    )
    response = page.goto(url)
    assert "default-src 'self'" in response.headers["content-security-policy"]
    page.wait_for_load_state("networkidle")
    if page.locator("#planner").count():
        expect(page.locator("#planner")).to_have_attribute("data-ready", "true")
    assert page.evaluate("window.__csp") == []
