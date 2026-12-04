from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand

from places import geonames


class Command(BaseCommand):
    help = (
        "Download (or reuse cached) GeoNames files, import countries, regions and cities, "
        "then load the reviewed tables in data/. Safe to run again."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--sample",
            action="store_true",
            help="Import the small bundled sample (data/sample/) instead of downloading.",
        )
        parser.add_argument(
            "--refresh", action="store_true", help="Download again even if the cache is fresh."
        )

    def handle(self, *args, sample, refresh, **options):
        if sample:
            folder = Path(settings.DATA_DIR) / "sample"
            self.stdout.write(f"Importing the sample dataset from {folder}")
        else:
            folder = geonames.fetch(refresh=refresh)
            self.stdout.write(f"GeoNames files in {folder}")

        result = geonames.import_folder(folder)
        self.stdout.write(
            f"Countries {result.countries}, regions {result.regions}, cities {result.cities}"
        )
        if result.skipped_bad_timezone or result.skipped_unknown_country:
            self.stdout.write(
                self.style.WARNING(
                    f"Skipped: {result.skipped_bad_timezone} with an unknown time zone, "
                    f"{result.skipped_unknown_country} with an unknown country"
                )
            )
        if result.not_in_file:
            self.stdout.write(
                f"{result.not_in_file} cities in the database are no longer in the file (kept)"
            )

        call_command("load_tables", allow_missing=sample, stdout=self.stdout, stderr=self.stderr)
