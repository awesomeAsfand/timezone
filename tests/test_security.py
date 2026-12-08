"""Content Security Policy and two-factor login for the admin."""

import io

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

pytestmark = pytest.mark.django_db


def directives(response):
    header = response["Content-Security-Policy"]
    return dict(part.strip().partition(" ")[::2] for part in header.split(";"))


def test_every_page_has_a_strict_policy(client):
    policy = directives(client.get("/about/"))

    assert policy["default-src"] == "'self'"
    assert policy["object-src"] == "'none'"
    assert policy["frame-ancestors"] == "'none'"
    # No inline scripts: only this site and Google Analytics may run code.
    assert "'unsafe-inline'" not in policy["script-src"]
    assert "https://*.googletagmanager.com" in policy["script-src"]
    assert "https://*.google-analytics.com" in policy["connect-src"]


def test_the_widget_keeps_its_own_framing_rule(client):
    policy = directives(client.get("/embed/clock/?c=london"))

    assert policy["frame-ancestors"] == "*"
    assert policy["default-src"] == "'self'"


def test_pages_have_no_inline_scripts(client):
    """Only JSON structured data may sit inside a <script> without a src."""
    import re

    html = client.get("/about/").content.decode()
    for attrs in re.findall(r"<script([^>]*)>", html):
        assert "src=" in attrs or 'type="application/ld+json"' in attrs, attrs


# ------------------------------------------------------------------- admin 2FA


@pytest.fixture
def staff(django_user_model):
    return django_user_model.objects.create_superuser("boss", "", "a-long-password-1")


def admin_login(client, device=None, token=""):
    data = {"username": "boss", "password": "a-long-password-1", "next": "/admin/"}
    if device:
        data |= {"otp_device": device.persistent_id, "otp_token": token}
    return client.post("/admin/login/", data)


@override_settings(ADMIN_REQUIRE_2FA=True)
def test_admin_refuses_a_password_alone(client, staff):
    TOTPDevice.objects.create(user=staff, name="phone", confirmed=True)

    response = admin_login(client)

    assert response.status_code == 200  # the form again, with an error
    assert client.get("/admin/").status_code == 302


@override_settings(ADMIN_REQUIRE_2FA=True)
def test_admin_accepts_password_and_code(client, staff):
    device = TOTPDevice.objects.create(user=staff, name="phone", confirmed=True)

    response = admin_login(client, device, str(totp(device.bin_key)).zfill(6))

    assert response.status_code == 302
    assert client.get("/admin/").status_code == 200


@override_settings(ADMIN_REQUIRE_2FA=True)
def test_a_logged_in_staff_user_without_a_code_is_not_let_in(client, staff):
    client.force_login(staff)
    assert client.get("/admin/").status_code == 302


@override_settings(ADMIN_REQUIRE_2FA=False)
def test_local_admin_needs_only_a_password(client, staff):
    assert admin_login(client).status_code == 302
    assert client.get("/admin/").status_code == 200


def test_production_turns_2fa_on(monkeypatch):
    from tests.test_settings import load_production

    prod = load_production(monkeypatch)
    assert prod.ADMIN_REQUIRE_2FA is True
    assert prod.CLIENT_IP_HEADER == "HTTP_X_REAL_IP"


def test_add_totp_prints_a_setup_key(staff):
    out = io.StringIO()
    call_command("add_totp", "boss", stdout=out)

    assert "setup key" in out.getvalue()
    assert TOTPDevice.objects.filter(user=staff, confirmed=True).count() == 1
    with pytest.raises(CommandError, match="--replace"):
        call_command("add_totp", "boss", stdout=io.StringIO())
    call_command("add_totp", "boss", "--replace", stdout=io.StringIO())
    assert TOTPDevice.objects.filter(user=staff).count() == 1
