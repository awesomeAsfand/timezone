from django.db import models


class ZoneAbbreviation(models.Model):
    """One meaning of a time zone abbreviation (data/abbreviations.csv).

    An ambiguous abbreviation (IST, CST, BST) has one row per meaning; the row marked
    primary is the meaning used on that abbreviation's pair pages, and the others appear in
    a disambiguation block. Where no meaning should win, every row is shared instead (AST):
    its pages show all meanings side by side, each with its label, "AST (UTC−4) – Atlantic".
    """

    NAME_SUFFIXES = (" Standard Time", " Daylight Time", " Summer Time", " Time")

    KIND_CHOICES = [
        ("standard", "Standard time (fixed offset)"),
        ("daylight", "Daylight or summer time (fixed offset)"),
        ("generic", "Follows the zone through clock changes (ET, PT)"),
        ("fixed", "A fixed reference (UTC)"),
    ]

    abbr = models.CharField(max_length=10)
    slug = models.SlugField(max_length=10)
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    utc_offset_minutes = models.IntegerField(null=True, blank=True)
    zone = models.CharField(max_length=64, help_text="Representative IANA zone")
    is_primary = models.BooleanField(default=False)
    is_shared = models.BooleanField(
        default=False, help_text="One of several equal meanings, shown side by side"
    )
    used_in = models.CharField(max_length=300, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["slug", "-is_primary", "name"]
        constraints = [
            models.UniqueConstraint(fields=["slug", "name"], name="abbr_slug_name_unique"),
            models.UniqueConstraint(
                fields=["slug"], condition=models.Q(is_primary=True), name="abbr_one_primary"
            ),
            models.CheckConstraint(
                condition=~models.Q(is_primary=True, is_shared=True),
                name="abbr_primary_or_shared",
            ),
        ]

    def __str__(self):
        return f"{self.abbr} ({self.name})"

    @property
    def short_name(self) -> str:
        """'Atlantic Standard Time' -> 'Atlantic', 'British Summer Time' -> 'British'."""
        for suffix in self.NAME_SUFFIXES:
            if self.name.endswith(suffix):
                return self.name[: -len(suffix)]
        return self.name

    @property
    def utc_label(self) -> str:
        """'UTC−8', or '' for a generic meaning (ET), which has no single offset."""
        from .timemath import format_offset_short

        if self.utc_offset_minutes is None:
            return ""
        return format_offset_short(self.utc_offset_minutes)

    @property
    def label(self) -> str:
        """How an ambiguous meaning is written on pages: 'AST (UTC−4) – Atlantic'."""
        from .timemath import format_offset_short

        if self.utc_offset_minutes is None:
            return f"{self.abbr} – {self.short_name}"
        return f"{self.abbr} ({format_offset_short(self.utc_offset_minutes)}) – {self.short_name}"


class AbbreviationPair(models.Model):
    """An approved zone-pair page, such as /pst-to-ist/ (data/abbreviation_pairs.csv)."""

    from_slug = models.SlugField(max_length=10)
    to_slug = models.SlugField(max_length=10)
    rank = models.PositiveSmallIntegerField()
    corridor = models.CharField(max_length=50, blank=True)

    class Meta:
        ordering = ["rank"]
        constraints = [
            models.UniqueConstraint(fields=["from_slug", "to_slug"], name="abbr_pair_unique")
        ]

    def __str__(self):
        return f"{self.from_slug}-to-{self.to_slug}"
