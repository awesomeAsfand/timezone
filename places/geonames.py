"""Download and import GeoNames data (CC BY 4.0, https://www.geonames.org/).

Files used, from https://download.geonames.org/export/dump/:
  countryInfo.txt       countries
  admin1CodesASCII.txt  first-level regions (states, provinces)
  cities15000.zip       places with more than 15,000 people, or capitals

Imports are upserts keyed on GeoNames ids, so running them again updates rows instead of
duplicating them. Slugs and top-city fields are never touched here.
"""

import io
import logging
import os
import time
import unicodedata
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from zoneinfo import available_timezones

from django.db import transaction

from .models import City, Country, Region
from .search import bump_search_version
from .text import fold, slugify

logger = logging.getLogger(__name__)

BASE_URL = "https://download.geonames.org/export/dump/"
FILES = {
    "countryInfo.txt": "countryInfo.txt",
    "admin1CodesASCII.txt": "admin1CodesASCII.txt",
    "cities15000.txt": "cities15000.zip",
}
MAX_AGE_SECONDS = 7 * 24 * 3600
MAX_ALTERNATE_NAMES = 40
BATCH = 2000


@dataclass
class ImportResult:
    countries: int = 0
    regions: int = 0
    cities: int = 0
    skipped_bad_timezone: int = 0
    skipped_unknown_country: int = 0
    not_in_file: int = 0


def download_dir() -> Path:
    path = Path(os.environ.get("DOWNLOAD_DIR", "/downloads")) / "geonames"
    path.mkdir(parents=True, exist_ok=True)
    return path


def fetch(refresh: bool = False) -> Path:
    """Download the GeoNames files into the download cache; reuse copies under a week old."""
    folder = download_dir()
    for remote in FILES.values():
        target = folder / remote
        fresh = target.exists() and time.time() - target.stat().st_mtime < MAX_AGE_SECONDS
        if fresh and not refresh:
            logger.info("Using cached %s", target)
            continue
        logger.info("Downloading %s", BASE_URL + remote)
        request = urllib.request.Request(BASE_URL + remote, headers={"User-Agent": "tz-importer"})
        partial = target.with_suffix(target.suffix + ".part")
        with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as out:
            while chunk := response.read(1 << 20):
                out.write(chunk)
        partial.replace(target)
    return folder


def read_lines(folder: Path, name: str) -> list[str]:
    """Read one GeoNames file, from the .txt or from the .zip it is published in."""
    plain = folder / name
    if plain.exists():
        return plain.read_text(encoding="utf-8").splitlines()
    archive = folder / FILES[name]
    with zipfile.ZipFile(archive) as zf, zf.open(name) as member:
        return io.TextIOWrapper(member, encoding="utf-8").read().splitlines()


def _is_latin(text: str) -> bool:
    letters = [ch for ch in text if ch.isalpha()]
    return bool(letters) and all(unicodedata.name(ch, "").startswith("LATIN") for ch in letters)


def build_search_text(name, ascii_name, alternates, region_name, country_name) -> str:
    """Folded names joined by ' | ': the name, then region and country (so "paris texas"
    matches a short stretch of text), then Latin-script alternate names."""
    parts = []

    def add(text):
        folded = fold(text or "")
        if folded and folded not in parts:
            parts.append(folded)

    for text in (name, ascii_name, region_name, country_name):
        add(text)
    fixed = len(parts)
    for alternate in alternates:
        if len(parts) - fixed >= MAX_ALTERNATE_NAMES:
            break
        if _is_latin(alternate):
            add(alternate)
    return " | ".join(parts)


def parse_countries(lines):
    for line in lines:
        if not line or line.startswith("#"):
            continue
        cols = line.split("\t")
        yield {
            "code": cols[0],
            "name": cols[4],
            "capital": cols[5],
            "population": int(cols[7] or 0),
            "continent": cols[8],
            "geonameid": int(cols[16]) if cols[16] else None,
        }


def parse_regions(lines):
    for line in lines:
        if not line:
            continue
        key, name, ascii_name, geonameid = line.split("\t")
        country, _, code = key.partition(".")
        yield {
            "country": country,
            "code": code,
            "name": name,
            "ascii_name": ascii_name,
            "geonameid": int(geonameid) if geonameid else None,
        }


def parse_cities(lines):
    for line in lines:
        if not line:
            continue
        cols = line.split("\t")
        yield {
            "geonameid": int(cols[0]),
            "name": cols[1],
            "ascii_name": cols[2],
            "alternates": [n for n in cols[3].split(",") if n],
            "latitude": Decimal(cols[4]),
            "longitude": Decimal(cols[5]),
            "feature_code": cols[7],
            "country": cols[8],
            "admin1": cols[10],
            "population": int(cols[14] or 0),
            "timezone": cols[17],
            "modified": date.fromisoformat(cols[18]) if cols[18] else None,
        }


@transaction.atomic
def import_folder(folder: Path) -> ImportResult:
    result = ImportResult()

    countries = [
        Country(slug=slugify(row["name"]), **row)
        for row in parse_countries(read_lines(folder, "countryInfo.txt"))
    ]
    Country.objects.bulk_create(
        countries,
        update_conflicts=True,
        unique_fields=["code"],
        update_fields=["name", "slug", "capital", "population", "continent", "geonameid"],
    )
    result.countries = len(countries)
    country_codes = {c.code for c in countries}
    country_names = {c.code: c.name for c in countries}

    regions = [
        Region(
            country_id=row["country"],
            code=row["code"],
            name=row["name"],
            ascii_name=row["ascii_name"],
            geonameid=row["geonameid"],
        )
        for row in parse_regions(read_lines(folder, "admin1CodesASCII.txt"))
        if row["country"] in country_codes
    ]
    Region.objects.bulk_create(
        regions,
        batch_size=BATCH,
        update_conflicts=True,
        unique_fields=["country", "code"],
        update_fields=["name", "ascii_name", "geonameid"],
    )
    result.regions = len(regions)
    region_ids = {
        (country, code): (pk, ascii_name)
        for pk, country, code, ascii_name in Region.objects.values_list(
            "pk", "country_id", "code", "ascii_name"
        )
    }

    zones = available_timezones()
    cities = []
    for row in parse_cities(read_lines(folder, "cities15000.txt")):
        if row["country"] not in country_codes:
            result.skipped_unknown_country += 1
            continue
        if row["timezone"] not in zones:
            logger.warning(
                "Skipping %s (%s): unknown time zone %r",
                row["name"],
                row["geonameid"],
                row["timezone"],
            )
            result.skipped_bad_timezone += 1
            continue
        region_id, region_name = region_ids.get((row["country"], row["admin1"]), (None, ""))
        cities.append(
            City(
                geonameid=row["geonameid"],
                name=row["name"],
                ascii_name=row["ascii_name"] or fold(row["name"]),
                country_id=row["country"],
                region_id=region_id,
                latitude=row["latitude"],
                longitude=row["longitude"],
                population=row["population"],
                timezone=row["timezone"],
                feature_code=row["feature_code"],
                search_text=build_search_text(
                    row["name"],
                    row["ascii_name"],
                    row["alternates"],
                    region_name,
                    country_names[row["country"]],
                ),
                geonames_modified=row["modified"],
            )
        )
    City.objects.bulk_create(
        cities,
        batch_size=BATCH,
        update_conflicts=True,
        unique_fields=["geonameid"],
        update_fields=[
            "name",
            "ascii_name",
            "country",
            "region",
            "latitude",
            "longitude",
            "population",
            "timezone",
            "feature_code",
            "search_text",
            "geonames_modified",
        ],
    )
    result.cities = len(cities)

    # Cities that left the file are kept: a published page may use their slug.
    imported = {c.geonameid for c in cities}
    result.not_in_file = City.objects.exclude(geonameid__in=imported).count()

    transaction.on_commit(bump_search_version)
    return result
