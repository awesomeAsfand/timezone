from django.db import models

from .registry import STATIC_PAGES


class PageQuerySet(models.QuerySet):
    def live(self):
        """Published pages that exist on the site. A static page in wave 1 whose view is
        built in a later phase (the widget page) goes live when it is added to the registry.
        Held pages are never live (hold_pages also unpublishes them; this is a safety net)."""
        return self.filter(published=True, held=False).exclude(
            models.Q(kind=Page.STATIC) & ~models.Q(key__in=list(STATIC_PAGES))
        )


class Page(models.Model):
    """One page the site can show Google. Only published pages are served (others return
    404), listed in sitemaps or linked. Waves release them in stages (release_wave)."""

    STATIC, CITY, CITY_PAIR, ZONE_PAIR = "static", "city", "city_pair", "zone_pair"
    PAIR_KINDS = (CITY_PAIR, ZONE_PAIR)
    # Why a page is held (pages/publishing.py, hold_pages).
    HELD_TWIN, HELD_REVERSE = "same-zone twin", "reverse"
    KIND_CHOICES = [
        (STATIC, "Static page"),
        (CITY, "City"),
        (CITY_PAIR, "City pair"),
        (ZONE_PAIR, "Zone pair"),
    ]

    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    key = models.CharField(max_length=120, help_text="Slug: london, karachi-to-london, pst-to-ist")
    path = models.CharField(max_length=200, unique=True)
    published = models.BooleanField(default=False, db_index=True)
    wave = models.PositiveSmallIntegerField(null=True, blank=True, db_index=True)
    published_at = models.DateTimeField(null=True, blank=True)
    held = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Kept out of publishing on purpose: it repeats another page (hold_pages)",
    )
    held_reason = models.CharField(
        max_length=40, blank=True, help_text='"same-zone twin" or "reverse"'
    )
    priority = models.PositiveIntegerField(
        default=0, help_text="Order for later waves: lower goes first (set by sync_pages)"
    )
    city = models.ForeignKey(
        "places.City", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    city_b = models.ForeignKey(
        "places.City", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    zone_pair = models.ForeignKey(
        "zones.AbbreviationPair", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    objects = PageQuerySet.as_manager()

    class Meta:
        ordering = ["priority"]
        constraints = [models.UniqueConstraint(fields=["kind", "key"], name="page_kind_key")]
        indexes = [models.Index(fields=["kind", "published", "priority"])]

    def __str__(self):
        return self.path

    @property
    def is_live(self) -> bool:
        return (
            self.published
            and not self.held
            and (self.kind != self.STATIC or self.key in STATIC_PAGES)
        )
