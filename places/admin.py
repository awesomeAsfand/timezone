from django.contrib import admin

from .models import City, Country, Region, WeekendRule


@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "continent", "population"]
    search_fields = ["code", "name"]


@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "country"]
    list_filter = ["country"]
    search_fields = ["name", "ascii_name"]


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = [
        "name",
        "region",
        "country",
        "population",
        "timezone",
        "slug",
        "page_rank",
        "pair_rank",
        "short_code",
    ]
    list_filter = ["country"]
    search_fields = ["name", "ascii_name", "slug"]
    readonly_fields = ["geonameid", "search_text", "geonames_modified"]
    autocomplete_fields = ["region"]
    list_select_related = ["country", "region"]


@admin.register(WeekendRule)
class WeekendRuleAdmin(admin.ModelAdmin):
    list_display = ["country", "region", "days", "status", "checked_on"]
    list_filter = ["status"]
    search_fields = ["country__name", "region__name"]
