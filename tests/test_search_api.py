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
