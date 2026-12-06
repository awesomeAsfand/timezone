import importlib

import pytest
from django.core.exceptions import ImproperlyConfigured

from config import env as env_module

PRODUCTION_ENV = {
    "DJANGO_SECRET_KEY": "x" * 50,
    "DJANGO_ALLOWED_HOSTS": "example.com,www.example.com",
    "DATABASE_URL": "postgres://u:p@db:5432/site",
    "REDIS_URL": "redis://redis:6379/0",
    "SITE_DOMAIN": "www.example.com",
}


def load_production(monkeypatch, overrides=None):
    for name, value in {**PRODUCTION_ENV, **(overrides or {})}.items():
        monkeypatch.setenv(name, value)
    import config.settings.base
    import config.settings.production

    importlib.reload(config.settings.base)
    return importlib.reload(config.settings.production)


def test_production_is_locked_down(monkeypatch):
    prod = load_production(monkeypatch)

    assert prod.DEBUG is False
    assert prod.ALLOWED_HOSTS == ["example.com", "www.example.com"]
    assert prod.CSRF_TRUSTED_ORIGINS == ["https://www.example.com"]
    assert prod.SESSION_COOKIE_SECURE and prod.CSRF_COOKIE_SECURE
    assert prod.SECURE_HSTS_SECONDS >= 31536000
    assert prod.SECURE_SSL_REDIRECT is True


def test_production_requires_allowed_hosts(monkeypatch):
    prod = load_production(monkeypatch, {"DJANGO_ALLOWED_HOSTS": ""})

    # An empty list makes Django refuse every request, which is the safe failure.
    assert prod.ALLOWED_HOSTS == []


def test_missing_required_setting_fails_loudly(monkeypatch):
    monkeypatch.delenv("DJANGO_SECRET_KEY", raising=False)

    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        env_module.env("DJANGO_SECRET_KEY")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("true", True), ("1", True), ("off", False), ("", False)],
)
def test_env_bool(monkeypatch, raw, expected):
    monkeypatch.setenv("FLAG", raw)
    assert env_module.env_bool("FLAG") is expected


def test_env_bool_rejects_nonsense(monkeypatch):
    monkeypatch.setenv("FLAG", "maybe")
    with pytest.raises(ImproperlyConfigured):
        env_module.env_bool("FLAG")


def test_env_list(monkeypatch):
    monkeypatch.setenv("HOSTS", " a.com, b.com ,,")
    assert env_module.env_list("HOSTS") == ["a.com", "b.com"]
