from django.core.management.base import BaseCommand

from pages.publishing import sync_pages


class Command(BaseCommand):
    help = "Create a page row for every city, city pair and zone pair the data allows."

    def handle(self, *args, **options):
        result = sync_pages()
        self.stdout.write(f"Pages: {result.total} ({result.created} new).")
        for path in result.conflicts:
            self.stdout.write(self.style.WARNING(f"  {path} is already used by another page."))
