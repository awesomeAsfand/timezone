"""Settings shared by every environment. Values come from environment variables."""

import re
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from config.env import env, env_bool, env_int, env_list

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

# The main address (with www), used in canonical links, sitemaps and embeds.
SITE_DOMAIN = env("SITE_DOMAIN", "www.example.com")  # the main address: www
SITE_NAME = env("SITE_NAME", "example.com")
# The person named on the About page, and the address on the Contact page (empty: the page
# says the address is coming; fill it in before launch).
SITE_OWNER = env("SITE_OWNER", "")  # empty: no name on the About page
CONTACT_EMAIL = env("CONTACT_EMAIL", "")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django.contrib.postgres",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "accounts",
    "core",
    "places",
    "zones",
    "pages",
]

MIDDLEWARE = [
    # Answers /healthz/ before host checks and HTTPS redirects, so probes from
    # inside the server work in every environment.
    "core.middleware.HealthCheckMiddleware",
    "core.middleware.ContentSecurityPolicyMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Marks a request as verified after a two-factor code (django-otp).
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.site",
            ],
        },
    },
]

DATABASES = {
    "default": dj_database_url.parse(
        env("DATABASE_URL"),
        conn_max_age=env_int("DATABASE_CONN_MAX_AGE", 60),
        conn_health_checks=True,
    )
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("REDIS_URL"),
        "KEY_PREFIX": env("CACHE_KEY_PREFIX", "tz"),
    }
}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
# Files WhiteNoise serves at the site root: /favicon.ico and /favicon.svg (scripts/favicon.py).
WHITENOISE_ROOT = BASE_DIR / "static" / "root"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# The admin lives at a non-default path in production (set DJANGO_ADMIN_URL).
ADMIN_URL = env("DJANGO_ADMIN_URL", "admin/")
# Two-factor login for the admin (an authenticator app code after the password). On in
# production, because the admin decides which pages Google sees; off locally. Add a code
# generator for a user with `python manage.py add_totp <username>`.
ADMIN_REQUIRE_2FA = env_bool("ADMIN_REQUIRE_2FA", False)
OTP_TOTP_ISSUER = SITE_NAME

# Content Security Policy, added to every response by core.middleware. No inline scripts
# anywhere (structured data is a JSON block, which CSP does not run); Google Analytics is
# allowed, as Google documents for GA4. Inline styles stay allowed: the planner sets bar
# heights and grid positions in style attributes. A view may set its own directives (the
# widget's frame-ancestors) and they win.
GA_HOSTS = "https://*.googletagmanager.com"
GA_DATA = "https://*.google-analytics.com https://*.analytics.google.com"
CONTENT_SECURITY_POLICY = {
    "default-src": "'self'",
    "script-src": f"'self' {GA_HOSTS}",
    "style-src": "'self' 'unsafe-inline'",
    "img-src": f"'self' data: {GA_DATA} {GA_HOSTS}",
    "connect-src": f"'self' {GA_DATA} {GA_HOSTS}",
    "font-src": "'self'",
    "object-src": "'none'",
    "base-uri": "'self'",
    "form-action": "'self'",
    "frame-ancestors": "'none'",
}

# Google Analytics 4 (behind the consent banner). Empty means no analytics code, no banner.
GA4_MEASUREMENT_ID = env("GA4_MEASUREMENT_ID", "")
if GA4_MEASUREMENT_ID and not re.fullmatch(r"G-[A-Z0-9]{4,20}", GA4_MEASUREMENT_ID):
    raise ImproperlyConfigured("GA4_MEASUREMENT_ID must look like G-XXXXXXXXXX.")

# The request header holding the visitor's real IP, set by the proxy in front of Django
# (Caddy passes Cloudflare's CF-Connecting-IP). Empty: use the connection's address.
CLIENT_IP_HEADER = env("CLIENT_IP_HEADER", "")
SEARCH_RATE_LIMIT_PER_MINUTE = env_int("SEARCH_RATE_LIMIT_PER_MINUTE", 120)

# Staged release to Google: pages published per wave after wave 1 (data/wave1.csv).
WAVE_SIZE = env_int("WAVE_SIZE", 150)
# Hold back same-zone twins: city pairs whose cities keep the same clocks and weekends as a
# live pair's, so every figure on the page repeats it (pages/publishing.py, hold_pages).
HOLD_SAME_ZONE_TWINS = env_bool("HOLD_SAME_ZONE_TWINS", True)
# robots.txt: AI training crawlers (GPTBot, ClaudeBot, Google-Extended, CCBot). Asfand chose
# to allow them (Phase 0). Search and answer crawlers are always allowed.
ROBOTS_ALLOW_AI_TRAINING = env_bool("ROBOTS_ALLOW_AI_TRAINING", True)
# IndexNow (Bing and others): a key of 8-128 letters, digits or dashes. Empty: no pings.
INDEXNOW_KEY = env("INDEXNOW_KEY", "")
# Whole-page cache (pages/cache.py). RELEASE is part of every cache key, so a deploy that
# changes templates never serves pages cached by the previous one; the deploy sets it to
# the image's git commit (Phase 6).
PAGE_CACHE = env_bool("PAGE_CACHE", True)
RELEASE = env("RELEASE", "dev")

# The data tables Asfand reviews (see docs/data-sources.md).
DATA_DIR = BASE_DIR / "data"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain"},
    },
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}
