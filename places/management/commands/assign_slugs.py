from django.core.management.base import BaseCommand

from places.slugs import assign_slugs


class Command(BaseCommand):
    help = "Give every city without a slug one. Existing slugs are never changed."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Development only: clear every slug and assign them all again.",
        )

    def handle(self, *args, reset, **options):
        if reset:
            self.stdout.write(self.style.WARNING("Clearing every slug first."))
        self.stdout.write(f"Slugs assigned: {assign_slugs(reset=reset)}")
