from django.conf import settings


def site(request):
    """Site-wide values every template may need."""
    from places.search import search_version
    from zones.timemath import tzdata_version

    return {
        "DATA_VERSION": f"{search_version()}.{tzdata_version()}",
        "SITE_NAME": settings.SITE_NAME,
        "SITE_DOMAIN": settings.SITE_DOMAIN,
        "SITE_OWNER": settings.SITE_OWNER,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "GA4_MEASUREMENT_ID": settings.GA4_MEASUREMENT_ID,
    }
