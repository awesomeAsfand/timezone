from django.contrib import admin

from .models import AbbreviationPair, ZoneAbbreviation


@admin.register(ZoneAbbreviation)
class ZoneAbbreviationAdmin(admin.ModelAdmin):
    list_display = ["abbr", "name", "kind", "utc_offset_minutes", "zone", "is_primary"]
    list_filter = ["kind", "is_primary"]
    search_fields = ["abbr", "name", "zone"]


@admin.register(AbbreviationPair)
class AbbreviationPairAdmin(admin.ModelAdmin):
    list_display = ["rank", "__str__", "corridor"]
    list_filter = ["corridor"]
