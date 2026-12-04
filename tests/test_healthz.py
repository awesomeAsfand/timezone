import pytest

from core import health

pytestmark = pytest.mark.django_db


def test_healthz_ok(client):
    response = client.get("/healthz/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "cache": "ok"}}
    assert response["Cache-Control"] == "no-store"
    assert response["X-Robots-Tag"] == "noindex"


def test_healthz_answers_any_host(client):
    # Probes come from inside the server as localhost, which production does not allow.
    response = client.get("/healthz/", HTTP_HOST="not-an-allowed-host.invalid")

    assert response.status_code == 200


def test_healthz_reports_cache_failure(client, monkeypatch):
    def broken_set(*args, **kwargs):
        raise ConnectionError("redis down")

    monkeypatch.setattr(health.cache, "set", broken_set)
    response = client.get("/healthz/")

    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "ok", "cache": "error"}


def test_healthz_reports_database_failure(client, monkeypatch):
    def broken_cursor(*args, **kwargs):
        raise ConnectionError("database down")

    monkeypatch.setattr(health.connection, "cursor", broken_cursor)
    response = client.get("/healthz/")

    assert response.status_code == 503
    assert response.json()["checks"]["database"] == "error"


def test_healthz_rejects_post(client):
    assert client.post("/healthz/").status_code == 405
