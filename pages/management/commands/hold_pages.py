from collections import Counter

from django.core.management.base import BaseCommand

from pages.publishing import apply_holds, published_holds


class Command(BaseCommand):
    help = (
        "Hold back published pair pages that repeat another published page: the reverse "
        "direction of a pair, and same-zone twins (every figure matches, only a city name "
        "differs). Held pages are unpublished and never published by a later wave; a held "
        "reverse redirects to the direction that stays, a held twin is 404. Running it again "
        "changes nothing."
    )

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="List the pages, hold nothing")

    def handle(self, *args, dry_run, **options):
        holds = published_holds()
        if not holds:
            self.stdout.write("Nothing to hold.")
            return
        for h in holds:
            self.stdout.write(f"  {h.page.path}  {h.reason} of {h.instead.path}")
        counts = Counter((h.page.kind, h.reason) for h in holds)
        summary = ", ".join(
            f"{n} {kind} ({reason})" for (kind, reason), n in sorted(counts.items())
        )
        if dry_run:
            self.stdout.write(f"Would hold {len(holds)} pages: {summary}.")
            return
        apply_holds(holds)
        self.stdout.write(self.style.SUCCESS(f"Held {len(holds)} pages: {summary}."))
        self.stdout.write("Add a row to docs/indexing-log.md.")
