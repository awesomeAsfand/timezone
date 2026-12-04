"""A small fixed-window rate limit backed by the cache (Redis in production)."""

import time
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse


def client_ip(request) -> str:
    """The visitor's IP. Behind Cloudflare and Caddy, read from the trusted header."""
    header = getattr(settings, "CLIENT_IP_HEADER", "")
    if header:
        value = request.META.get(header, "")
        if value:
            return value.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def rate_limit(name: str, per_minute: int):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            window = int(time.time() // 60)
            key = f"ratelimit:{name}:{client_ip(request)}:{window}"
            added = cache.add(key, 1, timeout=70)
            count = 1 if added else cache.incr(key)
            if count > per_minute:
                response = JsonResponse(
                    {"error": "Too many requests. Try again shortly."}, status=429
                )
                response["Retry-After"] = str(60 - int(time.time()) % 60)
                return response
            return view(request, *args, **kwargs)

        return wrapper

    return decorator
