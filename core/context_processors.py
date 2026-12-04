from django.conf import settings


def site(request):
    """Site-wide values every template may need."""
    return {
        "SITE_NAME": settings.SITE_NAME,
        "SITE_DOMAIN": settings.SITE_DOMAIN,
        "GA4_MEASUREMENT_ID": settings.GA4_MEASUREMENT_ID,
    }
