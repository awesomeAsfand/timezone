from django.urls import path

from . import views

app_name = "zones"

urlpatterns = [
    path("api/zones/", views.zone_data, name="zone_data"),
]
