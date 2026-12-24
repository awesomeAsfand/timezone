"""Every page type: status, title, canonical, robots, one H1, the answer sentence and Q&A in
the server's HTML, no current time baked in, and nothing unpublished reachable or linked."""

import io
import json
import re
from datetime import UTC, datetime

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.db.models import Q
from django.test import override_settings

from pages import views
from pages.models import Page

pytestmark = pytest.mark.django_db

PAGES = {
    "/": "World clock, time zone converter and meeting planner",
    "/time/london/": "Time in London, United Kingdom",
    "/london-to-new-york/": "London to New York City time",
    "/pst-to-ist/": "PST to IST",
    "/about/": "About this site",
    "/how-it-works/": "How it works",
    "/contact/": "Contact",
    "/privacy/": "Privacy",
    "/terms/": "Terms of use",
    "/widget/": "Free world clock widget for your website",
}


def html_of(client, url):
    response = client.get(url)
    assert response.status_code == 200, url
    return response.content.decode()


def head(html, pattern):
    match = re.search(pattern, html)
    return match.group(1) if match else None


def unpublished(kind):
    """The first page of a kind not yet released (held pages are tested on their own)."""
    return Page.objects.filter(kind=kind, published=False, held=False).order_by("priority").first()


@pytest.mark.parametrize("url,title", PAGES.items())
def test_page_types_render_with_title_canonical_and_robots(client, url, title):
    html = html_of(client, url)

    assert head(html, r"<title>(.*?)</title>").startswith(title)
    assert head(html, r'<link rel="canonical" href="([^"]+)"') == f"https://www.example.com{url}"
    assert head(html, r'<meta name="robots" content="([^"]+)"') == "index, follow"
    assert len(re.findall(r"<h1[\s>]", html)) == 1
    assert head(html, r'<meta name="description" content="([^"]+)"')
    assert head(html, r'<meta property="og:image" content="([^"]+)"').endswith(".png")
    assert "Updated <time datetime=" in html
    types = [json.loads(m)["@type"] for m in re.findall(r'ld\+json">(.*?)</script>', html)]
    assert "BreadcrumbList" in types and "WebPage" in types
    assert ("Organization" in types) == (url == "/")


@pytest.mark.parametrize(
    "url,answer",
    [
        ("/time/london/", "London is on Greenwich Mean Time (GMT, UTC+0) now."),
        ("/london-to-new-york/", "London is 5 hours ahead of New York City now;"),
        ("/pst-to-ist/", "PST (Pacific Standard Time, UTC−8) is 13 hours 30 minutes behind IST"),
        ("/widget/", "Add live clocks for up to 6 cities to any website"),
    ],
)
def test_answer_sentence_and_questions_are_in_the_server_html(client, monkeypatch, url, answer):
    monkeypatch.setattr(views, "now", lambda: datetime(2026, 12, 4, 12, tzinfo=UTC))
    html = html_of(client, url)

    after_h1 = html.split("</h1>", 1)[1]
    first_paragraph = re.search(r"<p[^>]*>(.*?)</p>", after_h1, re.S).group(1)
    assert answer in first_paragraph
    questions = re.findall(
        r"<h3[^>]*>(.*?)</h3>", html.split('id="qa-h"')[1].split("</section>")[0]
    )
    assert 4 <= len(questions) <= 6
    faq = [
        json.loads(m)
        for m in re.findall(r'ld\+json">(.*?)</script>', html)
        if json.loads(m)["@type"] == "FAQPage"
    ][0]
    assert [q["name"] for q in faq["mainEntity"]] == [q.replace("&#x27;", "'") for q in questions]


@pytest.mark.parametrize("url", ["/time/london/", "/london-to-new-york/", "/pst-to-ist/", "/"])
def test_no_current_time_is_baked_into_the_html(client, monkeypatch, url):
    """The same page rendered seven minutes apart, on the same day, is the same HTML: the
    clocks are drawn by JavaScript from the offsets in the page."""
    pages = []
    for minute in (0, 7):
        cache.clear()
        t = datetime(2026, 12, 4, 10, minute, tzinfo=UTC)
        monkeypatch.setattr(views, "now", lambda t=t: t)
        pages.append(html_of(client, url))
    assert pages[0] == pages[1]
    assert "10:07" not in pages[1] and "10:00 am" not in pages[0].split("<main")[1][:400]


def test_unpublished_pages_are_404_and_linked_from_nowhere(client):
    hidden = [unpublished(kind) for kind in (Page.CITY, Page.CITY_PAIR, Page.ZONE_PAIR)]
    hidden = [p for p in hidden if p]
    assert hidden
    for page in hidden:
        assert client.get(page.path).status_code == 404

    everywhere = "".join(
        html_of(client, url) for url in [*PAGES, "/sitemap.xml", "/llms.txt", "/search/?q=lon"]
    )
    everywhere += "".join(
        html_of(client, f"/sitemaps/{name}-1.xml") for name in views.SITEMAP_TYPES
    )
    for page in hidden:
        assert f'href="{page.path}"' not in everywhere
        assert f"https://www.example.com{page.path}" not in everywhere


def test_staff_can_preview_an_unpublished_page_but_it_is_noindex(client, django_user_model):
    page = unpublished(Page.CITY_PAIR)
    staff = django_user_model.objects.create_user("editor", password="x", is_staff=True)
    client.force_login(staff)

    html = html_of(client, page.path)
    assert "Preview: this page is not published" in html
    assert head(html, r'<meta name="robots" content="([^"]+)"') == "noindex, follow"


def test_sitemaps_list_published_pages_only_split_by_type(client):
    index = html_of(client, "/sitemap.xml")
    files = re.findall(r"<loc>(.*?)</loc>", index)
    assert files == [
        f"https://www.example.com/sitemaps/{name}-1.xml" for name in views.SITEMAP_TYPES
    ]
    assert len(re.findall(r"<lastmod>\d{4}-\d{2}-\d{2}</lastmod>", index)) == len(files)

    for name, kind in views.SITEMAP_TYPES.items():
        xml = html_of(client, f"/sitemaps/{name}-1.xml")
        urls = re.findall(r"<loc>https://www.example.com(.*?)</loc>", xml)
        live = set(Page.objects.live().filter(kind=kind).values_list("path", flat=True))
        assert set(urls) == live, name
        assert len(urls) == len(live)
    assert client.get("/sitemaps/cities-2.xml").status_code == 404
    assert client.get("/sitemaps/nothing-1.xml").status_code == 404


@pytest.mark.parametrize("allow", [True, False])
def test_robots_txt_follows_the_setting(client, allow):
    with override_settings(ROBOTS_ALLOW_AI_TRAINING=allow):
        text = client.get("/robots.txt").content.decode()

    assert "User-agent: *\nDisallow: /api/\nDisallow: /ics/\nAllow: /" in text
    assert "Sitemap: https://www.example.com/sitemap.xml" in text
    assert ("User-agent: GPTBot" in text) is not allow
    assert ("User-agent: ClaudeBot" in text) is not allow


def test_llms_txt_lists_live_pages(client):
    text = html_of(client, "/llms.txt")

    assert text.startswith("# example.com\n")
    assert "- [Time in London, United Kingdom](https://www.example.com/time/london/)" in text
    assert "- [PST to IST](https://www.example.com/pst-to-ist/)" in text
    assert "&amp;" not in text and "&#x27;" not in text


def test_search_page_is_noindex_and_links_live_pages(client):
    response = client.get("/search/", {"q": "london"})

    assert response["X-Robots-Tag"] == "noindex"
    html = response.content.decode()
    assert 'content="noindex, follow"' in html
    assert 'href="/time/london/"' in html


def test_404_page_offers_city_search(client):
    response = client.get("/no-such-page/")

    assert response.status_code == 404
    html = response.content.decode()
    assert 'action="/search/"' in html
    assert '<meta name="robots" content="noindex">' in html


def test_pair_page_planner_starts_with_its_two_cities(client):
    html = html_of(client, "/london-to-new-york/")

    preload = json.loads(
        html.split('id="planner-preload" type="application/json">')[1].split("</script>")[0]
    )
    assert preload == ["london", "new-york"]
    assert 'data-embedded="true"' in html
    assert 'id="pl-open"' not in html  # no link to the full planner under it any more
    assert len(re.findall(r"<h1[\s>]", html)) == 1


def test_old_planner_address_redirects_to_the_home_page(client):
    response = client.get("/meeting-planner/")
    assert response.status_code == 301 and response["Location"] == "/"
    for url in ["/", "/llms.txt", *(f"/sitemaps/{n}-1.xml" for n in views.SITEMAP_TYPES)]:
        assert "/meeting-planner/" not in html_of(client, url), url


def test_planner_page_renders_without_javascript(client):
    html = html_of(client, "/")

    # Headings and explanations are in the server's HTML; JavaScript fills in the figures.
    for text in ["Selected slot", "Best times", 'role="grid"']:
        assert text in html
    assert 'type="module"' in html and "js/planner/main.js" in html
    assert "GeoNames" in html  # attribution required by the CC BY 4.0 licence
    seed = json.loads(
        html.split('id="planner-seed" type="application/json">')[1].split("</script>")[0]
    )
    assert {"london", "new-york", "dubai"} <= {c["slug"] for c in seed}
    assert all("weekend" in c for c in seed)


def test_a_new_release_does_not_serve_the_old_cache(client, settings):
    settings.RELEASE = "one"
    first = html_of(client, "/about/")
    Page.objects.filter(key="about").update(published_at=datetime(2027, 1, 2, tzinfo=UTC))
    assert html_of(client, "/about/") == first  # cached (update() sends no signal)

    settings.RELEASE = "two"
    assert "2 January 2027" in html_of(client, "/about/")


def test_static_pages_carry_no_personal_details(client, settings):
    settings.SITE_OWNER = ""
    settings.CONTACT_EMAIL = ""
    for url in ("/how-it-works/", "/about/", "/contact/", "/privacy/", "/terms/"):
        html = html_of(client, url)
        assert "Data log" not in html and "Asfand" not in html, url
    assert "built and run by" not in html_of(client, "/about/")


def test_pair_page_puts_the_time_difference_in_a_card_under_best_times(client):
    html = html_of(client, "/london-to-new-york/")
    order = [
        "</h1>",
        "London is 5 hours ahead of New York City now;",  # the answer stays under the H1
        'id="pl-topshare"',  # the planner, with no heading block of its own
        'id="pl-bh"',  # Best times
        'id="pair-h"',
        "data-clock",
        'id="gap-h"',
        'id="tbl-h"',
        'id="ov-h"',
        'id="we-h"',
        'id="links-h"',
        'id="qa-h"',
    ]
    # Each marker must come after the one before (the answer is also in <head>, earlier).
    at = 0
    for marker in order:
        at = html.index(marker, at)
    assert html.index('id="qa-h"') < html.index("</main>")


def planner_rows(html):
    found = re.search(r'<script id="planner-preload" type="application/json">(.*?)</script>', html)
    return json.loads(found.group(1))


def test_zone_pair_page_opens_the_planner_with_its_zones(client):
    html = html_of(client, "/pst-to-ist/")
    assert planner_rows(html) == ["tz-pst", "tz-ist"]
    seed = re.search(r'<script id="planner-seed" type="application/json">(.*?)</script>', html)
    assert {"tz-pst", "tz-ist"} <= {c["slug"] for c in json.loads(seed.group(1))}
    # The heading and the answer come first, then the planner, then the tables.
    after_h1 = html.split("</h1>", 1)[1]
    assert after_h1.index("PST (Pacific Standard Time") < after_h1.index('id="pl-topshare"')
    assert after_h1.index('id="pl-topshare"') < after_h1.index('id="mean-h"')
    assert 'id="pl-h1"' not in html  # no "Plan a meeting" block: the grid is enough


def test_zone_pair_with_a_shared_abbreviation_shows_every_meaning(client):
    Page.objects.filter(key="ast-to-ist").update(published=True)
    cache.clear()
    assert planner_rows(html_of(client, "/ast-to-ist/")) == [
        "tz-ast-atlantic",
        "tz-ast-arabia",
        "tz-ist",
    ]


def test_home_links_every_wave_1_page_in_groups(client):
    html = html_of(client, "/")
    wave1 = Page.objects.live().filter(wave=1).exclude(kind=Page.STATIC)
    assert wave1.count() > 0
    for page in wave1:
        assert f'href="{page.path}"' in html, page.path
    # Grouped: cities by continent, pairs by where they start, each link fully named.
    assert "<dt>Europe</dt>" in html
    assert "<dt>London to</dt>" in html
    assert (
        '<a href="/london-to-new-york/"><span class="sr-only">London to </span>New York City'
        '<span class="sr-only"> time</span></a>'
    ) in html


def test_home_links_later_waves_once_they_are_released(client):
    html = html_of(client, "/")
    assert 'href="/tokyo-to-sydney/"' not in html
    call_command("release_wave", no_ping=True, stdout=io.StringIO())
    cache.clear()
    wave2 = Page.objects.live().filter(wave=2)
    assert wave2.count() > 0
    html = html_of(client, "/")
    for page in wave2:
        assert f'href="{page.path}"' in html, page.path


def test_home_link_groups_start_collapsed(client):
    html = html_of(client, "/")
    assert html.count('<details class="lcard">') == 3  # closed, but the links are in the HTML
    assert '<details class="lcard" open' not in html


def test_zone_pair_with_utc_shows_both_rows(client):
    Page.objects.filter(key="pst-to-utc").update(published=True)
    cache.clear()
    html = html_of(client, "/pst-to-utc/")
    assert planner_rows(html) == ["tz-pst", "tz-utc"]
    seed = re.search(r'<script id="planner-seed" type="application/json">(.*?)</script>', html)
    assert {"tz-pst", "tz-utc"} <= {c["slug"] for c in json.loads(seed.group(1))}


# ------------------------------------------------- seo.md fix 2: one direction of each pair


def test_the_other_direction_of_every_pair_redirects_to_the_one_that_stays(client):
    kept = Page.objects.live().filter(kind__in=Page.PAIR_KINDS)
    assert kept.count() == 42  # 27 city pairs, 15 zone pairs
    for page in kept:
        a, b = page.path.strip("/").split("-to-")
        response = client.get(f"/{b}-to-{a}/")
        assert response.status_code == 301, page.path
        assert response["Location"] == page.path


def test_held_twins_and_unknown_pairs_stay_404(client):
    # /delhi-to-london/ is a held twin, and so is its other direction: no page to send it to.
    for path in ["/london-to-delhi/", "/delhi-to-london/", "/london-to-toronto/"]:
        assert client.get(path).status_code == 404, path
    assert client.get("/london-to-atlantis/").status_code == 404
    assert client.get("/atlantis-to-london/").status_code == 404
    # Not yet released, and its other direction is not live either.
    page = unpublished(Page.CITY_PAIR)
    a, b = page.path.strip("/").split("-to-")
    assert not Page.objects.live().filter(path=f"/{b}-to-{a}/").exists()
    assert client.get(page.path).status_code == 404


def test_staff_preview_a_held_reverse_instead_of_being_redirected(client, django_user_model):
    staff = django_user_model.objects.create_user("editor", password="x", is_staff=True)
    client.force_login(staff)
    html = html_of(client, "/new-york-to-london/")
    assert "Preview: this page is not published" in html


def test_city_pages_link_their_pairs_from_either_side(client):
    html = html_of(client, "/time/tokyo/")
    for path, name in [
        ("/london-to-tokyo/", "London to Tokyo time"),
        ("/new-york-to-tokyo/", "New York City to Tokyo time"),
        ("/los-angeles-to-tokyo/", "Los Angeles to Tokyo time"),
    ]:
        assert f'href="{path}">{name}</a>' in html

    for city_page in Page.objects.live().filter(kind=Page.CITY).select_related("city"):
        pairs = (
            Page.objects.live()
            .filter(kind=Page.CITY_PAIR)
            .filter(Q(city=city_page.city) | Q(city_b=city_page.city))
            .order_by("priority")[:10]
        )
        html = html_of(client, city_page.path)
        for pair in pairs:
            assert f'href="{pair.path}"' in html, (city_page.path, pair.path)


def test_no_live_page_links_to_a_held_page(client):
    held = set(Page.objects.filter(held=True).values_list("path", flat=True))
    assert len(held) == 58
    for page in Page.objects.live():
        links = set(re.findall(r'href="(/[^"#?]*)', html_of(client, page.path)))
        assert not links & held, (page.path, links & held)


# --------------------------------------------- seo.md fix 4: no Email share button


def test_no_page_has_an_email_share_button_or_an_empty_email_link(client):
    # Cloudflare's email protection rewrote the button's href="mailto:" into a link to
    # /cdn-cgi/l/email-protection, which Googlebot crawled and got 404. The button is gone.
    urls = [
        *Page.objects.live().values_list("path", flat=True),
        "/meeting/?c=karachi,london,new-york&d=2026-12-07&t=09:00Z&len=60",
    ]
    for url in urls:
        html = html_of(client, url)
        assert 'href="mailto:"' not in html, url
        assert 'data-share="email"' not in html, url
    assert 'data-share="gmail"' in html  # the other send buttons stay


# ---------------------------------------------------- seo.md fix 5: the site icon


@pytest.mark.parametrize(
    "url,content_type", [("/favicon.ico", "image/"), ("/favicon.svg", "image/svg+xml")]
)
def test_the_site_icon_is_served_at_the_root(client, url, content_type):
    response = client.get(url)
    assert response.status_code == 200
    assert response["Content-Type"].startswith(content_type)
    body = b"".join(response.streaming_content) if response.streaming else response.content
    if url.endswith(".ico"):
        # An icon file (type 1) holding 2 images: 48 and 32 px.
        assert body[:6] == b"\x00\x00\x01\x00\x02\x00"
        assert (body[6], body[22]) == (48, 32)


@pytest.mark.parametrize("url", ["/", "/time/london/", "/london-to-new-york/", "/pst-to-ist/"])
def test_every_page_links_the_site_icon(client, url):
    html = html_of(client, url)
    assert '<link rel="icon" href="/favicon.ico" sizes="48x48">' in html
    assert '<link rel="icon" href="/favicon.svg" type="image/svg+xml">' in html
    assert client.get("/no-such-page/").content.decode().count('rel="icon"') == 2


# ------------------------------------------- seo.md fix 8: more links from city pages


@pytest.mark.parametrize(
    "url,links",
    [
        ("/time/abu-dhabi/", ["/time/dubai/"]),
        ("/time/toronto/", ["/time/new-york/"]),  # America/Toronto keeps New York's time
        ("/time/lahore/", ["/time/karachi/", "/time/islamabad/"]),
        ("/time/hong-kong/", ["/time/singapore/", "/time/manila/", "/time/shanghai/"]),
    ],
)
def test_city_pages_link_cities_with_the_same_time(client, url, links):
    html = html_of(client, url)
    assert "Cities with the same time as" in html
    for path in links:
        assert f'href="{path}">Time in ' in html, path


@pytest.mark.parametrize(
    "url,links",
    [
        ("/time/new-york/", ["/est-to-ist/", "/est-to-pst/", "/cst-to-est/"]),
        ("/time/mumbai/", ["/pst-to-ist/", "/est-to-ist/"]),
        ("/time/london/", ["/gmt-to-ist/", "/est-to-gmt/"]),
        ("/time/karachi/", ["/gmt-to-pkt/", "/gst-to-pkt/"]),
    ],
)
def test_city_pages_link_zone_pairs_of_their_main_abbreviation(client, url, links):
    html = html_of(client, url)
    for path in links:
        assert f'href="{path}"' in html, path


def test_zone_pair_links_follow_the_main_meaning_not_the_letters(client):
    # Manila shows "PST" (Philippine Standard Time) and Shanghai "CST" (China Standard
    # Time), but /pst-to-ist/ and /cst-to-ist/ are about US Pacific and US Central time.
    assert 'href="/pst-' not in html_of(client, "/time/manila/")
    assert 'href="/cst-' not in html_of(client, "/time/shanghai/")
    assert "Time zone converters" not in html_of(client, "/time/toronto/")  # accepted limit


def test_city_page_links_are_live_and_at_most_six_of_each_kind(client):
    live = set(Page.objects.live().values_list("path", flat=True))
    for page in Page.objects.live().filter(kind=Page.CITY):
        html = html_of(client, page.path)
        main = html.split('id="cmp-h"')[1].split("</section>")[0]
        cities = re.findall(r'href="(/time/[^"]+)">Time in ', main)
        zones = re.findall(r'href="(/[a-z]+-to-[a-z]+/)">[A-Z]+ to [A-Z]+</a>', main)
        assert page.path not in cities
        assert len(cities) <= 6 and len(zones) <= 6, page.path
        assert set(cities) | set(zones) <= live, page.path
