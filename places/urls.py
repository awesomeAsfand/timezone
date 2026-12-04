from django.urls import path

from . import views

app_name = "places"

urlpatterns = [
    path("api/cities/", views.city_search, name="city_search"),
    path("api/cities/lookup/", views.city_lookup, name="city_lookup"),
]
