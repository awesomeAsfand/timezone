from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from places.loaders import DataError, load_top_cities, load_weekends
from places.search import bump_search_version
from places.slugs import assign_slugs
from zones.loaders import load_abbreviation_pairs, load_abbreviations


class Command(BaseCommand):
    help = (
        "Load data/weekends.csv, data/abbreviations.csv, data/abbreviation_pairs.csv and "
        "data/top_cities.csv, then give new cities their slugs. Run after editing a table."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--allow-missing",
            action="store_true",
            help="Skip top cities that are not in the database (for the sample dataset).",
        )

    def handle(self, *args, allow_missing, **options):
        data = Path(settings.DATA_DIR)
        steps = [
            ("Weekend rules", lambda: load_weekends(data / "weekends.csv")),
            ("Abbreviations", lambda: load_abbreviations(data / "abbreviations.csv")),
            (
                "Abbreviation pairs",
                lambda: load_abbreviation_pairs(data / "abbreviation_pairs.csv"),
            ),
            ("Top cities", lambda: load_top_cities(data / "top_cities.csv", allow_missing)),
        ]
        try:
            for label, step in steps:
                result = step()
                line = f"{label}: {result.loaded} loaded"
                if result.skipped:
                    line += f", {result.skipped} skipped"
                self.stdout.write(line)
                for warning in result.warnings:
                    self.stdout.write(self.style.WARNING(f"  {warning}"))
        except DataError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(f"Slugs assigned: {assign_slugs()}")
        bump_search_version()  # cached search results carry ranks, weekends and abbreviations
        from pages.publishing import sync_pages

        pages = sync_pages()
        self.stdout.write(f"Pages: {pages.total} ({pages.created} new)")
        self.stdout.write(self.style.SUCCESS("Done."))
