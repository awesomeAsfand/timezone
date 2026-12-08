from django.conf import settings
from django.http import JsonResponse

from .health import run_checks

HEALTH_PATH = "/healthz/"
CSP = "Content-Security-Policy"


class HealthCheckMiddleware:
    """Answer /healthz/ first, before host validation and the HTTPS redirect.

    Docker and the deploy job call it from inside the server as http://localhost, which
    is neither an allowed host nor HTTPS in production.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path != HEALTH_PATH:
            return self.get_response(request)
        if request.method not in {"GET", "HEAD"}:
            return JsonResponse({"error": "method not allowed"}, status=405)

        checks = run_checks()
        healthy = all(value == "ok" for value in checks.values())
        response = JsonResponse(
            {"status": "ok" if healthy else "error", "checks": checks},
            status=200 if healthy else 503,
        )
        response["Cache-Control"] = "no-store"
        response["X-Robots-Tag"] = "noindex"
        return response


class ContentSecurityPolicyMiddleware:
    """Add settings.CONTENT_SECURITY_POLICY to every response.

    A view that sets its own header (the widget sets `frame-ancestors *`) keeps those
    directives; the rest of the policy is filled in around them.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        policy = dict(getattr(settings, "CONTENT_SECURITY_POLICY", {}))
        for part in response.get(CSP, "").split(";"):
            name, _, value = part.strip().partition(" ")
            if name:
                policy[name] = value.strip()
        if policy:
            response[CSP] = "; ".join(f"{name} {value}" for name, value in policy.items())
        return response
