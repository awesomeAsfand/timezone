from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from pages.publishing import indexnow_ping, next_wave, plan_wave, release, wave_file
from pages.seo import absolute


class Command(BaseCommand):
    help = (
        "Publish the next wave of pages: its approved list (data/wave2.csv for wave 2) if it "
        "has one, otherwise the next pages by priority. "
        "Release a new wave only when 70% of published pages show as indexed in Search Console "
        "(see BRIEF.md and docs/indexing-log.md)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--size", type=int, help=f"Pages in this wave (default {settings.WAVE_SIZE})"
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="List the pages, publish nothing"
        )
        parser.add_argument("--no-ping", action="store_true", help="Do not notify IndexNow")

    def handle(self, *args, size, dry_run, no_ping, **options):
        listed = wave_file(next_wave())
        if size and listed.exists():
            raise CommandError(
                f"This wave has an approved list, data/{listed.name}: run without --size."
            )
        wave = plan_wave(size)
        for missing in wave.missing:
            self.stdout.write(self.style.WARNING(f"  Not in the database, skipped: {missing}"))
        if wave.skipped:
            self.stdout.write(
                f"  Passed over {len(wave.skipped)} pages that would repeat a live page or an "
                "earlier page of this wave (reverse directions and same-zone twins)."
            )
        if not wave.pages:
            self.stdout.write("Nothing left to publish.")
            return
        counts = {}
        for page in wave.pages:
            counts[page.kind] = counts.get(page.kind, 0) + 1
        summary = ", ".join(f"{n} {kind}" for kind, n in counts.items())
        if dry_run:
            for page in wave.pages:
                self.stdout.write(f"  {page.path}")
            self.stdout.write(
                f"Wave {wave.wave} would publish {len(wave.pages)} pages ({summary})."
            )
            return

        release(wave)
        self.stdout.write(
            self.style.SUCCESS(f"Wave {wave.wave}: published {len(wave.pages)} pages ({summary}).")
        )
        if (
            no_ping
            or not settings.INDEXNOW_KEY
            or settings.SITE_DOMAIN.removeprefix("www.") == "example.com"
        ):
            self.stdout.write("IndexNow not notified (no key, no real domain, or --no-ping).")
        else:
            urls = [absolute(p.path) for p in wave.pages if p.is_live]
            status = indexnow_ping(urls)
            self.stdout.write(f"IndexNow notified of {len(urls)} URLs (HTTP {status}).")
        self.stdout.write("Add this wave to docs/indexing-log.md.")
