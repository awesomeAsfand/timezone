from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models

WEEKDAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]  # ISO weekday 1-7


class Country(models.Model):
    """A country or territory from GeoNames' countryInfo.txt."""

    code = models.CharField(max_length=2, primary_key=True, help_text="ISO 3166-1 alpha-2")
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200, unique=True)
    capital = models.CharField(max_length=200, blank=True)
    continent = models.CharField(max_length=2, blank=True)
    population = models.BigIntegerField(default=0)
    geonameid = models.IntegerField(null=True, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "countries"

    def __str__(self):
        return self.name


class Region(models.Model):
    """A first-level division (state, province, emirate) from admin1CodesASCII.txt."""

    country = models.ForeignKey(Country, on_delete=models.CASCADE, related_name="regions")
    code = models.CharField(max_length=20, help_text="GeoNames admin1 code")
    name = models.CharField(max_length=200)
    ascii_name = models.CharField(max_length=200)
    geonameid = models.IntegerField(null=True, blank=True)

    class Meta:
        ordering = ["country", "name"]
        constraints = [
            models.UniqueConstraint(fields=["country", "code"], name="region_country_code_unique")
        ]

    def __str__(self):
        return f"{self.name}, {self.country_id}"


class City(models.Model):
    """A populated place from GeoNames' cities15000 file.

    Every city works in search and the planner. Only top cities (see data/top_cities.csv)
    get pages, and only once a release wave publishes them.
    """

    geonameid = models.IntegerField(unique=True)
    name = models.CharField(max_length=200)
    ascii_name = models.CharField(max_length=200)
    # Assigned once and never changed (published URLs use it). See places/slugs.py.
    slug = models.SlugField(max_length=200, unique=True, null=True, blank=True)
    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name="cities")
    region = models.ForeignKey(
        Region, on_delete=models.SET_NULL, null=True, blank=True, related_name="cities"
    )
    latitude = models.DecimalField(max_digits=9, decimal_places=5)
    longitude = models.DecimalField(max_digits=9, decimal_places=5)
    population = models.BigIntegerField(default=0)
    timezone = models.CharField(max_length=64, help_text="IANA time zone, for example Asia/Karachi")
    feature_code = models.CharField(max_length=10, blank=True)
    # Folded name, ASCII name and Latin-script alternate names, for search.
    search_text = models.TextField(blank=True)
    geonames_modified = models.DateField(null=True, blank=True)

    # From data/top_cities.csv (empty for every other city).
    page_rank = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="1-300: this city gets a city page"
    )
    pair_rank = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="1-100: this city gets city-pair pages"
    )
    short_code = models.CharField(
        max_length=8, unique=True, null=True, blank=True, help_text="Short code for slot links"
    )
    preferred_slug = models.SlugField(
        max_length=200,
        blank=True,
        help_text="Slug to use instead of the GeoNames name (cologne, not koln). "
        "Applies only when the city gets its first slug.",
    )

    class Meta:
        ordering = ["-population"]
        verbose_name_plural = "cities"
        indexes = [
            GinIndex(
                name="city_search_trgm",
                fields=["search_text"],
                opclasses=["gin_trgm_ops"],
            ),
            models.Index(fields=["page_rank"], name="city_page_rank"),
        ]

    def __str__(self):
        return f"{self.name}, {self.country_id}"

    @property
    def display_region(self) -> str:
        return self.region.name if self.region_id else ""


class WeekendRule(models.Model):
    """Weekend days for a country, or for one region of it (data/weekends.csv)."""

    STATUS_CHOICES = [
        ("verified", "Verified against the cited source"),
        ("default", "Saturday-Sunday default, not individually checked"),
        ("needs_review", "Uncertain or recently changed: needs review"),
    ]

    country = models.ForeignKey(Country, on_delete=models.CASCADE, related_name="weekend_rules")
    region = models.ForeignKey(
        Region, on_delete=models.CASCADE, null=True, blank=True, related_name="weekend_rules"
    )
    days = ArrayField(models.PositiveSmallIntegerField(), help_text="ISO weekdays, Monday = 1")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES)
    source_url = models.URLField(max_length=500)
    checked_on = models.DateField()
    notes = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["country"],
                condition=models.Q(region__isnull=True),
                name="weekend_one_rule_per_country",
            ),
            models.UniqueConstraint(
                fields=["country", "region"],
                condition=models.Q(region__isnull=False),
                name="weekend_one_rule_per_region",
            ),
        ]

    def __str__(self):
        place = self.region or self.country
        return f"{place}: {'-'.join(WEEKDAY_NAMES[d - 1] for d in self.days)}"
