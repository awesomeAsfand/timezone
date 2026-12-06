from django.conf import settings
from django.urls import path, re_path
from django.views.generic import RedirectView

from . import extras, views

app_name = "pages"

urlpatterns = [
    path("", views.home, name="home"),
    # The planner lives on the home page only; the old address is kept as a permanent redirect.
    # Browsers carry a city list after # over to the new address.
    path("meeting-planner/", RedirectView.as_view(url="/", permanent=True)),
    path("time/<slug:slug>/", views.city_page, name="city"),
    path("about/", views.static_page, {"key": "about"}, name="about"),
    path("how-it-works/", views.static_page, {"key": "how-it-works"}, name="how_it_works"),
    path("contact/", views.static_page, {"key": "contact"}, name="contact"),
    path("privacy/", views.static_page, {"key": "privacy"}, name="privacy"),
    path("terms/", views.static_page, {"key": "terms"}, name="terms"),
    path("search/", views.search, name="search"),
    path("meeting/", extras.meeting, name="meeting"),
    path("ics/", extras.ics_file, name="ics"),
    path("widget/", extras.widget, name="widget"),
    path("embed/clock/", extras.embed_clock, name="embed_clock"),
    path("robots.txt", views.robots_txt, name="robots"),
    path("llms.txt", views.llms_txt, name="llms"),
    path("sitemap.xml", views.sitemap_index, name="sitemap_index"),
    path("sitemaps/<slug:name>-<int:number>.xml", views.sitemap, name="sitemap"),
    # /karachi-to-london/ and /pst-to-ist/. Slugs never contain "-to-", so the first one
    # splits the pair. Keep this last: it matches any single path segment with "-to-".
    re_path(r"^(?P<a>[a-z0-9-]+?)-to-(?P<b>[a-z0-9-]+)/$", views.pair_page, name="pair"),
]

if settings.INDEXNOW_KEY:
    urlpatterns.insert(0, path(f"{settings.INDEXNOW_KEY}.txt", views.indexnow_key))
