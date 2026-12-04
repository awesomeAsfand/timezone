import pytest
from django.test import RequestFactory, override_settings

from core.ratelimit import rate_limit
from places import views
from places.search import search_cities

pytestmark = pytest.mark.django_db


def names(query):
    return [c.name for c in search_cities(query)]


def test_exact_name_first():
    assert names("karachi")[0] == "Karachi"
    assert names("London")[0] == "London"  # London, England before London, Ontario


def test_accents_do_not_matter():
    assert names("sao paulo")[0] == "São Paulo"
    assert names("São Paulo")[0] == "São Paulo"
    assert names("zurich")[0] == "Zürich"


def test_typos_are_tolerated():
    assert "São Paulo" in names("sao pualo")
    assert "Karachi" in names("karachy")


def test_alternate_names_match():
    assert names("bombay")[0] == "Mumbai"


def test_region_narrows_the_match():
    assert names("portland maine")[0] == "Portland"
    assert search_cities("portland maine")[0].region.name == "Maine"


def test_short_or_empty_query_returns_nothing():
    assert names("") == []
    assert names("k") == []
    assert names("!!") == []


def test_api_response(client):
    response = client.get("/api/cities/", {"q": "dubai"})

    assert response.status_code == 200
    assert response["X-Robots-Tag"] == "noindex"
    first = response.json()["results"][0]
    assert first["name"] == "Dubai"
    assert first["timezone"] == "Asia/Dubai"
    assert first["country_code"] == "AE"
    assert first["slug"] == "dubai"


def test_api_limit_is_capped(client):
    response = client.get("/api/cities/", {"q": "san", "limit": "500"})
    assert len(response.json()["results"]) <= 25


def test_api_rejects_post(client):
    assert client.post("/api/cities/", {"q": "dubai"}).status_code == 405


@override_settings(CLIENT_IP_HEADER="HTTP_X_REAL_IP")
def test_api_rate_limit():
    # The view's limit is fixed when it is defined, so wrap the undecorated view with a
    # small limit: require_GET -> rate_limit -> view.
    undecorated = views.city_search.__wrapped__.__wrapped__
    limited = rate_limit("test", per_minute=3)(undecorated)
    factory = RequestFactory()
    codes = [
        limited(
            factory.get("/api/cities/", {"q": "dubai"}, HTTP_X_REAL_IP="203.0.113.9")
        ).status_code
        for _ in range(4)
    ]
    assert codes == [200, 200, 200, 429]
    other = limited(factory.get("/api/cities/", {"q": "dubai"}, HTTP_X_REAL_IP="203.0.113.10"))
    assert other.status_code == 200


# --- short names, zone abbreviations, weekends and lookups (the planner's needs)


def test_short_alternate_names_match_whole():
    assert search_cities("nyc")[0].slug == "new-york"
    assert search_cities("la")[0].slug == "los-angeles"


def test_long_alternate_names_get_no_bonus():
    assert names("karchi")[0] == "Karachi"  # Qarshi's alternate names include "Karchi"


def results(client, q):
    return client.get("/api/cities/", {"q": q}).json()["results"]


def test_abbreviation_gives_the_zone_then_its_city(client):
    found = [(r["slug"], r["via"]) for r in results(client, "PST")[:2]]
    assert found == [
        ("tz-pst", "Time zone · Pacific Standard Time, always UTC−8"),
        ("los-angeles", "City · on PST (UTC−8) part of the year"),
    ]
    assert [r["slug"] for r in results(client, "gmt")[:2]] == ["tz-gmt", "london"]


def test_shared_abbreviation_gives_every_meaning(client):
    found = [(r["timezone"], r["via"]) for r in results(client, "ast") if "via" in r]
    assert found == [
        ("Etc/GMT+4", "Time zone · Atlantic Standard Time, always UTC−4"),
        ("Etc/GMT-3", "Time zone · Arabia Standard Time, always UTC+3"),
        ("America/Halifax", "City · on AST (UTC−4) part of the year"),
        ("Asia/Riyadh", "City · on AST (UTC+3) all year"),
    ]


def test_utc_is_a_row(client):
    first = results(client, "utc")[0]
    assert (first["slug"], first["timezone"], first["weekend"]) == ("utc", "Etc/UTC", [6, 7])


def test_payload_carries_weekend(client):
    assert results(client, "riyadh")[0]["weekend"] == [5, 6]
    assert results(client, "sharjah")[0]["weekend"] == [5, 6, 7]  # region rule
    assert results(client, "london")[0]["weekend"] == [6, 7]


def test_lookup_keeps_order_and_drops_unknown(client):
    response = client.get("/api/cities/lookup/", {"slugs": "riyadh,nope,utc,london,BAD!"})

    assert response.status_code == 200
    assert response["X-Robots-Tag"] == "noindex"
    data = response.json()
    assert [c["slug"] for c in data["results"]] == ["riyadh", "utc", "london"]
    assert data["tz_city"] is None


@pytest.mark.parametrize(
    ("tz", "slug"),
    [
        ("Asia/Karachi", "karachi"),
        ("Europe/London", "london"),
        ("Asia/Calcutta", "mumbai"),  # an old name no city uses: same offsets stand in
        ("UTC", "utc"),
    ],
)
def test_lookup_city_for_timezone(client, tz, slug):
    data = client.get("/api/cities/lookup/", {"tz": tz}).json()
    assert data["tz_city"]["slug"] == slug


def test_lookup_unknown_timezone(client):
    assert client.get("/api/cities/lookup/", {"tz": "Mars/Olympus"}).json()["tz_city"] is None
