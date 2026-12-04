"""Local development in Docker Compose."""

from config.env import env_bool

from .base import *  # noqa: F403

DEBUG = env_bool("DJANGO_DEBUG", True)

# Serve static files straight from the source folders; no collectstatic needed locally.
WHITENOISE_USE_FINDERS = True
WHITENOISE_AUTOREFRESH = True

# Template edits show at once; set PAGE_CACHE=true in .env to try the cache locally.
PAGE_CACHE = env_bool("PAGE_CACHE", False)
