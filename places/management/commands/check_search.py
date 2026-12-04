import json
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from places.search import search_cities

CASES = settings.BASE_DIR / "tests" / "fixtures" / "search_cases.json"


class Command(BaseCommand):
    help = (
        "Check that city search ranks the expected city first for known queries. Run it "
        "against the full import after changing the search ranking."
    )

    def handle(self, *args, **options):
        cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
        failures = 0
        slowest = 0.0
        for case in cases:
            started = time.perf_counter()
            results = search_cities(case["q"], 1)
            slowest = max(slowest, time.perf_counter() - started)
            top = results[0] if results else None
            ok = (
                top is not None
                and top.name == case["name"]
                and top.country_id == case["country"]
                and ("region" not in case or (top.region and top.region.name == case["region"]))
            )
            if not ok:
                failures += 1
                got = f"{top.name}, {top.display_region}, {top.country_id}" if top else "nothing"
                self.stdout.write(self.style.ERROR(f"{case['q']!r}: got {got}"))
        self.stdout.write(f"{len(cases) - failures} of {len(cases)} passed; slowest {slowest:.3f}s")
        if failures:
            raise CommandError(f"{failures} search cases failed.")
