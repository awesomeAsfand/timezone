"""The planner in a real browser: loading, adding cities, selecting slots, typed times,
city settings, saved state, small screens, accessibility and the time-data fallback."""

import json
import re
from datetime import datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import expect

PLANNER = "/"


def open_planner(page, cities=""):
    page.goto(PLANNER + (f"#{cities}" if cities else ""))
    expect(page.locator("#planner")).to_have_attribute("data-ready", "true")


def row_names(page):
    return page.locator("#pl-grid .nm b").all_inner_texts()


def expect_rows(page, names):
    expect(page.locator("#pl-grid .nm b")).to_have_text(names)


def test_planner_loads(page, errors):
    # A Tuesday: on a weekend no one is in working hours and "Best times" is rightly empty.
    page.clock.install(time="2026-12-08T10:00:00Z")
    open_planner(page, "london,new-york,dubai")

    assert row_names(page) == ["London", "New York City", "Dubai"]
    expect(page.locator("#pl-grid [role=gridcell]")).to_have_count(3 * 24)
    expect(page.locator("#pl-src")).to_be_hidden()  # the source line shows only on fallback
    expect(page.locator("#pl-best li").first).to_be_visible()
    assert errors == []


def test_home_city_follows_the_visitors_time_zone(browser, base_url):
    context = browser.new_context(base_url=base_url, timezone_id="Asia/Karachi")
    page = context.new_page()
    open_planner(page)

    assert row_names(page)[0] == "Karachi"
    assert len(row_names(page)) == 5
    context.close()


def test_add_a_city(page, errors):
    open_planner(page, "london,dubai")

    page.fill("#pl-addq", "tokyo")
    option = page.locator("#pl-sug [role=option]").first
    expect(option).to_contain_text("Tokyo")
    expect(page.locator("#pl-addq")).to_have_attribute("aria-expanded", "true")
    page.press("#pl-addq", "Enter")

    expect_rows(page, ["London", "Dubai", "Tokyo"])
    assert page.evaluate("location.hash") == "#london,dubai,tokyo"
    assert errors == []


def test_add_a_time_zone_by_abbreviation(page, errors):
    open_planner(page, "london")

    page.fill("#pl-addq", "PST")
    options = page.locator("#pl-sug [role=option]")
    expect(options.nth(0)).to_contain_text("Time zone · Pacific Standard Time, always UTC−8")
    expect(options.nth(1)).to_contain_text("Los Angeles")
    options.nth(0).click()

    expect_rows(page, ["London", "PST"])
    assert page.evaluate("() => location.hash") == "#london,tz-pst"
    # PST is UTC−8 all year: 8 hours behind London in winter, 7 in summer (BST).
    expect(page.locator("#pl-grid .nm").nth(1)).to_contain_text(re.compile(r"−[78]h"))

    page.fill("#pl-addq", "PST")  # PST is on the list now, so only its city is offered
    page.locator("#pl-sug [role=option]", has_text="Los Angeles").click()
    expect_rows(page, ["London", "PST", "Los Angeles"])
    assert errors == []


def test_nst_row_at_a_fixed_half_hour_offset(page, errors):
    open_planner(page, "london")
    page.fill("#pl-addq", "NST")
    option = page.locator("#pl-sug [role=option]").first
    expect(option).to_contain_text("Newfoundland Standard Time, always UTC−3:30")
    option.click()
    expect_rows(page, ["London", "NST"])
    # London is UTC+0 in winter and UTC+1 in summer.
    expect(page.locator("#pl-grid .nm").nth(1)).to_contain_text(re.compile(r"−(3|4):30h"))
    assert errors == []


def test_api_requests_carry_the_data_version(page):
    urls = []
    page.on("request", lambda r: urls.append(r.url) if "/api/" in r.url else None)
    open_planner(page, "london,karachi")
    version = page.locator('meta[name="data-version"]').get_attribute("content")
    assert version and urls
    assert all(u.endswith(f"&v={quote(version, safe='')}") for u in urls), urls


def test_pick_a_date_button_covers_the_date_box(page):
    page.emulate_media(color_scheme="dark")
    open_planner(page, "london")
    box = page.locator("#pl-dpick")
    assert box.get_attribute("type") == "date"
    label = page.locator("label.dpick")
    expect(label).to_be_visible()
    expect(label).to_contain_text("Pick a date")
    # The date box fills its label, so a click anywhere on "Pick a date" opens the calendar.
    assert box.bounding_box() == label.bounding_box()


def test_drag_to_select_a_slot(page):
    open_planner(page, "london,new-york")

    start = page.locator('#pl-grid .c[data-r="1"][data-i="13"]').bounding_box()
    end = page.locator('#pl-grid .c[data-r="1"][data-i="15"]').bounding_box()
    page.mouse.move(start["x"] + 5, start["y"] + 5)
    page.mouse.down()
    page.mouse.move(end["x"] + 10, end["y"] + 5, steps=5)
    page.mouse.up()

    expect(page.locator("#pl-slen")).to_have_text("3 h")
    expect(page.locator("#pl-stitle")).to_contain_text("1:00 pm – 4:00 pm London time")
    expect(page.locator('#pl-grid [role=gridcell][aria-selected="true"]')).to_have_count(2 * 3)


def test_grid_works_by_keyboard(page):
    open_planner(page, "london,new-york")

    page.locator('#pl-grid .c[data-r="1"][data-i="9"]').click()
    page.keyboard.press("ArrowRight")
    expect(page.locator("#pl-stitle")).to_contain_text("10:00 am – 11:00 am London")
    page.keyboard.press("Shift+ArrowRight")
    page.keyboard.press("Shift+ArrowRight")
    expect(page.locator("#pl-slen")).to_have_text("3 h")
    page.keyboard.press("ArrowDown")  # to New York's row: focus moves, selection stays
    focused = page.evaluate(
        "document.activeElement.dataset.r + ':' + document.activeElement.dataset.c"
    )
    assert focused == "2:13"
    expect(page.locator("#pl-slen")).to_have_text("3 h")

    # Only one grid cell is in the tab order (roving tabindex).
    expect(page.locator('#pl-grid [tabindex="0"]')).to_have_count(1)
    page.keyboard.press("Home")
    expect(page.locator(":focus")).to_contain_text("New York City")
    page.keyboard.press("Enter")
    expect(page.locator("#pl-dlg")).to_be_visible()


def london_time_of(hour, place_tz, days_ahead):
    place = ZoneInfo(place_tz)
    day = datetime.now(place).date() + timedelta(days=days_ahead)
    london = datetime(day.year, day.month, day.day, hour, tzinfo=place).astimezone(
        ZoneInfo("Europe/London")
    )
    return f"{london.hour % 12 or 12}:{london.minute:02d} {'am' if london.hour < 12 else 'pm'}"


def test_typed_time_selects_the_slot(page):
    open_planner(page, "london,dubai")

    page.fill("#pl-ask", "3pm Dubai tomorrow")
    page.press("#pl-ask", "Enter")

    expect(page.locator("#pl-res")).to_contain_text("3:00 pm Dubai")
    expect(page.locator("#pl-stitle")).to_contain_text(london_time_of(15, "Asia/Dubai", 1))


def test_typed_time_adds_an_unlisted_city(page):
    open_planner(page, "london")

    page.fill("#pl-ask", "noon NYC")
    page.press("#pl-ask", "Enter")

    expect(page.locator("#pl-res")).to_contain_text("12:00 pm New York City")
    expect_rows(page, ["London", "New York City"])


def test_typed_time_explains_bad_input(page):
    open_planner(page, "london")

    page.fill("#pl-ask", "hello")
    page.press("#pl-ask", "Enter")
    expect(page.locator("#pl-res")).to_have_text("Type a time and a city, like 3pm Dubai.")

    page.fill("#pl-ask", "3pm Xqzzyville")
    page.press("#pl-ask", "Enter")
    expect(page.locator("#pl-res")).to_contain_text("No city found")


def expect_weekend_cells(page, row, count):
    expect(page.locator(f'#pl-grid .c.we[data-r="{row}"]')).to_have_count(count)


def test_weekends_come_from_the_approved_table_and_can_be_changed(page):
    open_planner(page, "london,riyadh")
    page.fill("#pl-dpick", "2027-01-15")  # a Friday
    page.dispatch_event("#pl-dpick", "change")
    expect(page.locator("#pl-stitle")).to_contain_text("Fri 15 Jan")

    expect_weekend_cells(page, 1, 0)  # London: Saturday-Sunday
    expect_weekend_cells(page, 2, 24)  # Riyadh: Friday-Saturday

    page.locator("#pl-grid .nm").first.click()
    expect(page.locator("#pl-wnote")).to_contain_text("Usual weekend in United Kingdom: Sat, Sun")
    page.locator('#pl-wkd button[data-d="5"]').click()
    page.locator("#pl-done").click()
    expect_weekend_cells(page, 1, 24)

    page.reload()  # the change is kept in this browser
    expect(page.locator("#planner")).to_have_attribute("data-ready", "true")
    page.fill("#pl-dpick", "2027-01-15")
    page.dispatch_event("#pl-dpick", "change")
    expect(page.locator("#pl-stitle")).to_contain_text("Fri 15 Jan")
    expect_weekend_cells(page, 1, 24)


def test_city_settings_reorder_and_remove(page):
    open_planner(page, "london,dubai,tokyo")

    page.locator("#pl-grid .nm").nth(2).click()  # Tokyo
    page.locator("#pl-dh").click()  # make home
    expect_rows(page, ["Tokyo", "London", "Dubai"])
    page.locator("#pl-grid .nm").nth(2).click()  # Dubai
    page.locator("#pl-dr").click()
    expect_rows(page, ["Tokyo", "London"])
    assert page.evaluate("location.hash") == "#tokyo,london"


def test_address_and_storage_restore_the_list(page):
    open_planner(page, "riyadh,karachi")
    page.locator("#pl-f24").click()

    page.goto(PLANNER)  # no list in the address: local storage has it
    expect(page.locator("#planner")).to_have_attribute("data-ready", "true")
    expect_rows(page, ["Riyadh", "Karachi"])
    expect(page.locator("#pl-f24")).to_have_attribute("aria-pressed", "true")

    page.evaluate("location.hash = '#sydney,london'")  # a pasted link
    expect_rows(page, ["Sydney", "London"])


def test_no_horizontal_overflow_on_a_phone(page):
    page.set_viewport_size({"width": 375, "height": 800})
    open_planner(page, "london,new-york,dubai,tokyo")

    assert page.evaluate("document.documentElement.scrollWidth") <= 375
    # The grid scrolls inside its own box instead.
    assert page.evaluate("document.getElementById('pl-sc').scrollWidth") > 375


def test_server_rules_win_over_the_browser(page):
    """Pretend the server knows of a rule change the browser does not (Karachi moving to
    UTC+6): the planner must follow the server."""

    def patched(route):
        data = route.fetch().json()
        if "Asia/Karachi" in data["zones"]:
            data["zones"]["Asia/Karachi"] = {"offset": 360, "transitions": []}
        route.fulfill(json=data)

    page.route("**/api/zones/**", patched)
    open_planner(page, "london,karachi")

    expect(page.locator("#pl-grid .nm .pill").nth(1)).to_have_text("+6h")


def test_falls_back_to_browser_rules(page, errors):
    page.route("**/api/zones/**", lambda route: route.abort())
    open_planner(page, "london,karachi")

    expect(page.locator("#pl-src")).to_be_visible()
    expect(page.locator("#pl-src")).to_contain_text("browser's time zone rules")
    expect(page.locator("#pl-grid [role=gridcell]")).to_have_count(48)
    assert [e for e in errors if "Failed to load resource" not in e] == []


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("url", ["/", PLANNER])
def test_accessibility_scan(page, url, scheme):
    page.emulate_media(color_scheme=scheme)
    page.goto(url + "#london,riyadh,karachi")
    expect(page.locator("#planner")).to_have_attribute("data-ready", "true")

    results = Axe().run(page)

    assert results.violations_count == 0, json.dumps(
        [
            {"id": v["id"], "nodes": [n["target"] for n in v["nodes"]][:5]}
            for v in results.response["violations"]
        ],
        indent=1,
    )


def test_settings_dialog_accessibility(page):
    open_planner(page, "london,riyadh")
    page.locator("#pl-grid .nm").first.click()
    expect(page.locator("#pl-dlg")).to_be_visible()

    results = Axe().run(page)
    assert results.violations_count == 0, results.generate_report()
    page.keyboard.press("Escape")
    expect(page.locator("#pl-dlg")).to_be_hidden()


def test_touch_targets_are_at_least_44px(page):
    open_planner(page, "london,new-york")
    small = page.evaluate(
        """() => [...document.querySelectorAll(
            '#planner button, #planner input, #planner select, #planner a, #pl-grid [data-c]')]
          .filter((el) => el.offsetParent !== null)
          // Examples inside a sentence are inline targets, exempt under WCAG 2.5.8.
          // The row buttons beside a city's name repeat the city dialog's full-size ones
          // (WCAG 2.5.8's equivalent-control exception). The add and convert boxes are 32px
          // on purpose (Asfand), above WCAG 2.5.8's 24px; checked separately below.
          .filter((el) => !el.matches('.ra-b') && !el.closest('.gin'))
          .map((el) => ({id: el.id || el.className || el.tagName, r: el.getBoundingClientRect()}))
          .filter((x) => x.r.width < 44 || x.r.height < 44)
          .map((x) => `${x.id} ${Math.round(x.r.width)}x${Math.round(x.r.height)}`)"""
    )
    assert small == []


def test_api_answers_are_never_indexed(page):
    response = page.request.get("/api/zones/?tz=Asia/Karachi&from=2026-12-01&to=2027-01-01")
    assert response.headers["x-robots-tag"] == "noindex"
    assert re.match(r"^\d{4}[a-z]$", response.json()["tzdata"])


def test_current_time_line_sits_inside_its_hour(page):
    # 00:10 on a Saturday in Karachi: the line belongs a sixth of the way into the first hour.
    page.clock.install(time="2026-12-04T19:10:00Z")
    open_planner(page, "karachi,london,new-york")

    line = page.locator("#pl-grid .now i").bounding_box()
    first = page.locator('#pl-grid .c[data-r="1"][data-i="0"]').bounding_box()
    assert first["x"] <= line["x"] <= first["x"] + first["width"]
    assert line["x"] - first["x"] == pytest.approx(first["width"] / 6, abs=2)


def test_every_hour_is_labelled_and_new_days_are_tagged(page):
    page.clock.install(time="2026-12-04T19:10:00Z")  # Saturday 5 December, 00:10 in Karachi
    open_planner(page, "karachi,london,new-york")

    expect(page.locator("#pl-gcorner")).to_have_text(re.compile(r"Sat 5 Decs*Karachi time"))
    expect(page.locator("#pl-count")).to_have_text("3 of 12")
    expect(page.locator("#pl-grid .nm .pill")).to_have_text(["Home", "−5h", "−10h"])
    # Karachi's first hour is midnight, so it carries the day's tag.
    expect(page.locator('#pl-grid .c[data-r="1"][data-i="0"] .dtag')).to_have_text("Sat 5 Dec")
    # New York's day starts ten hours into Karachi's: that cell still shows its hour.
    ny_midnight = page.locator('#pl-grid .c[data-r="3"][data-i="10"]')
    expect(ny_midnight.locator(".dtag")).to_have_text("Sat 5 Dec")
    expect(ny_midnight.locator(".v")).to_have_text(re.compile(r"^12\s*am$"))
    expect(page.locator('#pl-grid .c[data-r="3"] .dtag')).to_have_count(1)


def test_slot_summary_and_best_times_follow_the_selection(page):
    page.clock.install(time="2026-12-08T06:00:00Z")  # a Tuesday
    open_planner(page, "london,new-york")
    expect(page.locator("#pl-ttitle")).to_have_text(page.locator("#pl-stitle").inner_text())
    first = page.locator("#pl-best .bt").first
    expect(first.locator(".cta")).to_have_text("Select")
    first.click()  # 2 pm – 5 pm in London: 9 am – noon in New York
    expect(first).to_have_attribute("aria-pressed", "true")
    expect(first.locator(".cta")).to_have_text("Selected")
    expect(page.locator("#pl-tfit")).to_have_text("Everyone working")
    page.locator('#pl-grid .c[data-r="1"][data-i="2"]').click()  # 2 am in London
    expect(first).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#pl-tfit")).to_have_text("0 of 2 working")


def test_make_home_and_remove_beside_each_city_name(page):
    open_planner(page, "london,tokyo,dubai")
    home = page.locator('#pl-grid .ra-b[data-act="home"]')
    remove = page.locator('#pl-grid .ra-b[data-act="remove"]')
    expect(home).to_have_count(2)  # not on the home row
    expect(remove).to_have_count(3)

    page.locator('#pl-grid .ra-b[title="Make Dubai home"]').click()
    assert row_names(page) == ["Dubai", "London", "Tokyo"]
    assert "#dubai,london,tokyo" in page.url

    page.locator('#pl-grid .ra-b[title="Remove London"]').click()
    assert row_names(page) == ["Dubai", "Tokyo"]
    page.locator('#pl-grid .ra-b[title="Remove Tokyo"]').click()
    assert row_names(page) == ["Dubai"]
    expect(page.locator("#pl-grid .ra")).to_have_count(0)  # the last city stays


def test_input_row_sits_in_the_grid_card(page):
    open_planner(page, "london,new-york")
    row = page.locator(".gridcard .gin")
    expect(row.locator("#pl-addq")).to_be_visible()
    expect(row.locator("#pl-ask")).to_be_visible()
    assert row.locator("#pl-addq").bounding_box()["x"] < row.locator("#pl-ask").bounding_box()["x"]
    expect(page.locator("#pl-res")).to_have_text("")  # no examples line
    for sel in ["#pl-addq", "#pl-ask", ".gin .btn.go"]:
        box = page.locator(sel).bounding_box()
        assert box["height"] >= 24, sel  # WCAG 2.5.8 (AA)


def test_city_suggestions_are_not_cut_off_by_the_grid_card(page):
    open_planner(page, "london,new-york")
    page.fill("#pl-addq", "tok")
    option = page.locator("#pl-sug [role=option]").first
    expect(option).to_be_visible()
    box = option.bounding_box()
    hit = page.evaluate(
        "([x, y]) => document.elementFromPoint(x, y)?.closest('#pl-sug') !== null",
        [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2],
    )
    assert hit


# --------------------------------------------------------------- the phone layout
# Phones (600px and narrower) get an app layout: one box, two weeks of day pills, a toolbar
# above the grid, the slot in a bar at the bottom and sheets for sharing, cities and the menu.


@pytest.fixture
def phone(browser, base_url):
    context = browser.new_context(
        base_url=base_url, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
    )
    page = context.new_page()
    yield page
    context.close()


def test_phone_layout_swaps_the_desktop_parts(phone):
    phone.clock.install(time="2026-12-08T06:00:00Z")  # a Tuesday
    open_planner(phone, "london,new-york")
    for sel in [
        "#pl-topshare",
        ".slotp",
        "#pl-askf",
        "#pl-prev",
        "#pl-next",
        ".site-hd .nav-links",
        "#site-q",
    ]:
        expect(phone.locator(sel)).to_be_hidden()
    for sel in [".gbar", "#pl-bar", ".hd-acts", "#pl-grid .ra"]:
        expect(phone.locator(sel).first).to_be_visible()
    expect(phone.locator(".hero h1")).to_be_visible()  # the h1 stays, only smaller
    expect(phone.locator("#pl-days button")).to_have_count(14)
    expect(phone.locator("#pl-days button").nth(13)).to_be_attached()
    expect(phone.locator("#pl-gdate")).to_have_text("Tue 8 Dec")
    # Each name shows the city's time in the slot; the Best button its overlap.
    expect(phone.locator("#pl-grid .nm .st").first).to_be_visible()
    expect(phone.locator("#pl-gbest")).to_have_text("Best · 2/2")


def test_wide_screens_show_one_week_and_no_phone_parts(page):
    open_planner(page, "london,new-york")
    visible = page.locator("#pl-days button:visible")
    expect(visible).to_have_count(7)
    for sel in [".gbar", "#pl-bar", ".hd-acts", "#pl-grid .nm .st"]:
        expect(page.locator(sel).first).to_be_hidden()


def test_phone_tap_moves_the_slot_and_the_bar_sets_its_length(phone):
    phone.clock.install(time="2026-12-08T06:00:00Z")
    open_planner(phone, "london,new-york")
    bar = phone.locator("#pl-bar")
    expect(bar).to_be_visible()
    bar.locator('[data-len="1"]').tap()
    bar.locator('[data-len="1"]').tap()
    expect(phone.locator("#pl-blen")).to_have_text("3 h")
    phone.locator('#pl-grid .c[data-r="1"][data-i="10"]').tap()  # 10 am in London
    expect(phone.locator("#pl-blen")).to_have_text("3 h")  # a tap keeps the length
    expect(phone.locator("#pl-btitle")).to_have_text("Tue 8 Dec · 10 am – 1 pm")
    expect(phone.locator('#pl-grid [role=gridcell][aria-selected="true"]')).to_have_count(2 * 3)
    expect(phone.locator("#pl-grid .nm .st").nth(1)).to_have_text("5 am")  # New York
    bar.locator('[data-len="-1"]').tap()
    expect(phone.locator("#pl-blen")).to_have_text("2 h")
    phone.locator("#pl-gbest").tap()
    expect(phone.locator("#pl-bfit")).to_have_text("Everyone working")
    phone.locator(
        '#pl-grid .c[data-r="1"][data-i="22"]'
    ).tap()  # near the end: stays inside the day
    expect(phone.locator('#pl-grid .c[data-r="1"][aria-selected="true"]').last).to_have_attribute(
        "data-i", "23"
    )


def test_phone_bar_steps_aside_below_the_planner(phone):
    open_planner(phone, "london,new-york")
    expect(phone.locator("#planner")).to_have_class(re.compile(r"\bbar-on\b"))
    phone.locator(".site-ft").scroll_into_view_if_needed()
    expect(phone.locator("#planner")).not_to_have_class(re.compile(r"\bbar-on\b"))
    expect(phone.locator("#pl-bar")).to_be_hidden()


def test_phone_box_converts_a_typed_time(phone):
    open_planner(phone, "london,dubai")
    phone.fill("#pl-addq", "3pm Dubai tomorrow")
    option = phone.locator("#pl-sug [role=option]")
    expect(option).to_have_count(1)
    expect(option).to_contain_text("Convert")
    phone.press("#pl-addq", "Enter")
    expect(phone.locator("#pl-res")).to_contain_text("3:00 pm Dubai")
    expect(phone.locator("#pl-addq")).to_have_value("")
    phone.fill("#pl-addq", "tokyo")  # a city still searches
    expect(phone.locator("#pl-sug [role=option]").first).to_contain_text("Tokyo")


def test_phone_clock_switch_in_the_toolbar(phone):
    open_planner(phone, "london")
    phone.locator('.gbar [data-fmt="24"]').tap()
    expect(phone.locator('.gbar [data-fmt="24"]')).to_have_attribute("aria-pressed", "true")
    expect(phone.locator("#pl-f24")).to_have_attribute("aria-pressed", "true")
    expect(phone.locator("#pl-grid .nm .st").first).to_have_text(re.compile(r"^\d\d:\d\d$"))


def test_phone_now_goes_to_today_and_the_current_hour(phone):
    phone.clock.install(time="2026-12-08T13:20:00Z")
    open_planner(phone, "london")
    phone.locator("#pl-days button").nth(3).tap()
    expect(phone.locator("#pl-gdate")).to_have_text("Fri 11 Dec")
    phone.locator("#pl-now").tap()
    expect(phone.locator("#pl-gdate")).to_have_text("Tue 8 Dec")
    expect(phone.locator('#pl-grid .c[data-r="1"][data-i="13"]')).to_have_attribute(
        "aria-selected", "true"
    )


def test_phone_share_sheet(phone, errors):
    open_planner(phone, "london,new-york")
    phone.locator("#pl-bar .pb-share").tap()
    sheet = phone.locator("#pl-shs")
    expect(sheet).to_be_visible()
    expect(sheet.locator("a[data-share=google]")).to_have_attribute(
        "href", re.compile(r"^https://calendar\.google\.com/.+")
    )
    expect(sheet.get_by_role("link", name="WhatsApp")).to_be_visible()
    expect(sheet.locator("[data-share=email]")).to_have_count(0)  # no Email (Fix 4)
    sheet.locator("#pl-title2").fill("Standup")
    expect(phone.locator("#pl-title")).to_have_value("Standup")
    expect(sheet.locator("a[data-share=google]")).to_have_attribute("href", re.compile(r"Standup"))
    sheet.get_by_role("button", name="Close").tap()
    expect(sheet).to_be_hidden()
    assert errors == []


def test_phone_city_sheet_closes_by_dragging_its_handle(phone):
    open_planner(phone, "london,tokyo")
    phone.locator("#pl-grid .nm").nth(1).tap()
    dlg = phone.locator("#pl-dlg")
    expect(dlg).to_be_visible()
    phone.wait_for_timeout(400)  # let it finish sliding up
    box = dlg.locator(".grab").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    phone.mouse.move(x, y)
    phone.mouse.down()
    phone.mouse.move(x, y + 150, steps=5)
    phone.mouse.up()
    expect(dlg).to_be_hidden()


def test_phone_menu_sheet(phone):
    open_planner(phone, "london")
    phone.get_by_role("button", name="Menu").tap()
    menu = phone.locator("#menu")
    expect(menu).to_be_visible()
    expect(menu.get_by_role("link", name="How it works")).to_be_visible()
    menu.locator('[data-theme-set="dark"]').tap()
    expect(phone.locator("html")).to_have_attribute("data-theme", "dark")
    expect(phone.locator('#theme-toggle [data-theme-set="dark"]')).to_have_attribute(
        "aria-pressed", "true"
    )
    menu.get_by_role("button", name="Close").tap()
    expect(menu).to_be_hidden()
    phone.get_by_role("button", name="Find a city").tap()
    expect(phone.locator("#menu-q")).to_be_focused()


def test_phone_how_to_starts_closed(phone, page):
    open_planner(phone)
    expect(phone.locator("details.use")).not_to_have_attribute("open", "")
    open_planner(page)
    expect(page.locator("details.use")).to_have_attribute("open", "")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_phone_accessibility_scan(phone, scheme):
    phone.emulate_media(color_scheme=scheme)
    open_planner(phone, "london,riyadh,karachi")
    for opener, sheet in [
        (None, None),
        ("#pl-bar .pb-share", "#pl-shs"),
        ('.hd-ib[aria-label="Menu"]', "#menu"),
    ]:
        if opener:
            phone.locator(opener).tap()
            expect(phone.locator(sheet)).to_be_visible()
        results = Axe().run(phone)
        assert results.violations_count == 0, json.dumps(
            [
                {"id": v["id"], "nodes": [n["target"] for n in v["nodes"]][:5]}
                for v in results.response["violations"]
            ],
            indent=1,
        )
        if sheet:
            phone.keyboard.press("Escape")


def test_phone_grid_fade_goes_at_the_last_hour(phone):
    open_planner(phone, "london,new-york")
    scw = phone.locator(".scw")
    phone.evaluate("document.getElementById('pl-sc').scrollLeft = 0")
    expect(scw).not_to_have_class(re.compile(r"\bend\b"))
    phone.evaluate("const sc = document.getElementById('pl-sc'); sc.scrollLeft = sc.scrollWidth")
    expect(scw).to_have_class(re.compile(r"\bend\b"))
