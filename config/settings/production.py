"""Production on the Droplet, behind Cloudflare and Caddy."""

from config.env import env, env_bool, env_int, env_list

from .base import *  # noqa: F403
from .base import LOGGING, SITE_DOMAIN

DEBUG = False

# No defaults here: production must name its hosts explicitly.
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", f"https://{SITE_DOMAIN}")

# Caddy terminates HTTPS and tells Django the original scheme.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SECURE_HSTS_SECONDS = env_int("DJANGO_HSTS_SECONDS", 60 * 60 * 24 * 365)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DJANGO_HSTS_INCLUDE_SUBDOMAINS", True)
SECURE_HSTS_PRELOAD = env_bool("DJANGO_HSTS_PRELOAD", False)
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
X_FRAME_OPTIONS = "DENY"

# The admin asks for an authenticator code after the password (django-otp).
ADMIN_REQUIRE_2FA = env_bool("ADMIN_REQUIRE_2FA", True)
# Caddy puts the visitor's IP (Cloudflare's CF-Connecting-IP) in X-Real-IP.
CLIENT_IP_HEADER = env("CLIENT_IP_HEADER", "HTTP_X_REAL_IP")

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "config.storage.StaticStorage"},
}

# HSTS preload is a one-way, hard-to-undo choice; it stays off unless Asfand opts in.
SILENCED_SYSTEM_CHECKS = [] if SECURE_HSTS_PRELOAD else ["security.W021"]

LOGGING["root"]["level"] = env("LOG_LEVEL", "WARNING")
