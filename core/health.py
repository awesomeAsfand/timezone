"""The health check behind /healthz/, used by Docker, the deploy job and uptime monitoring."""

import logging

from django.core.cache import cache
from django.db import connection

logger = logging.getLogger(__name__)


def run_checks() -> dict[str, str]:
    """Return a status per dependency: "ok" or "error"."""
    results = {}

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        results["database"] = "ok"
    except Exception:
        logger.exception("Health check: database unreachable")
        results["database"] = "error"

    try:
        cache.set("healthz", "1", timeout=10)
        if cache.get("healthz") != "1":
            raise RuntimeError("cache read did not return the value written")
        results["cache"] = "ok"
    except Exception:
        logger.exception("Health check: cache unreachable")
        results["cache"] = "error"

    return results
