"""Importers, slugs, weekends and the data tables, run against the 150-city sample."""

import csv
from datetime import date
from pathlib import Path

import pytest
from django.conf import settings

from places import geonames
from places.loaders import DataError, load_top_cities, load_weekends
from places.models import City, Country, Region, WeekendRule
from places.slugs import assign_slugs
from places.text import fold, slugify
from places.weekends import DEFAULT_WEEKEND, format_days, is_weekend, parse_days, weekend_for
from zones.loaders import load_abbreviations
from zones.models import AbbreviationPair, ZoneAbbreviation

pytestmark = pytest.mark.django_db

SAMPLE = Path(settings.DATA_DIR) / "sample"


def city(name, country, region=None):
    qs = City.objects.filter(name=name, country_id=country)
    if region:
        qs = qs.filter(region__name=region)
    return qs.get()


# --- text and slugs


@pytest.mark.parametrize(
    ("text", "slug"),
    [
        ("São Paulo", "sao-paulo"),
        ("St. John's", "st-johns"),
        ("Xi’an", "xian"),
        ("İzmir", "izmir"),
        ("Düsseldorf", "dusseldorf"),
        ("Łódź", "lodz"),
        ("Reykjavík", "reykjavik"),
    ],
)
def test_slugify(text, slug):
    assert slugify(text) == slug


def test_fold_removes_accents():
    assert fold("  Bogotá  D.C. ") == "bogota d.c."


def test_slug_collisions():
    assert city("London", "GB").slug == "london"
    assert city("London", "CA").slug == "london-ontario"
    assert city("Portland", "US", "Oregon").slug == "portland"  # a top city keeps the bare name
    assert city("Portland", "US", "Maine").slug == "portland-maine"
    assert city("Hyderabad", "IN").slug == "hyderabad"
    assert city("Hyderabad", "PK").slug == "hyderabad-sindh"
    assert city("Frankfurt am Main", "DE").slug == "frankfurt"  # preferred slug
    assert city("New York City", "US").slug == "new-york"  # preferred slug
    assert city("Panama City", "US").slug == "panama-city-florida"


def test_every_city_has_a_unique_slug_without_to():
    slugs = list(City.objects.values_list("slug", flat=True))
    assert None not in slugs
    assert len(slugs) == len(set(slugs))
    assert not [s for s in slugs if "-to-" in s]


def test_existing_slugs_never_change():
    london = city("London", "GB")
    City.objects.filter(pk=london.pk).update(slug="london-was-here")
    assert assign_slugs() == 0
    london.refresh_from_db()
    assert london.slug == "london-was-here"


# --- importer


def test_sample_import_counts():
    assert City.objects.count() == 150
    assert Country.objects.count() == 252
    karachi = city("Karachi", "PK")
    assert karachi.timezone == "Asia/Karachi"
    assert karachi.region.name == "Sindh"
    assert "karachi" in karachi.search_text


def test_import_is_idempotent():
    before = (City.objects.count(), Region.objects.count(), Country.objects.count())
    slugs = dict(City.objects.values_list("geonameid", "slug"))

    geonames.import_folder(SAMPLE)

    assert (City.objects.count(), Region.objects.count(), Country.objects.count()) == before
    assert dict(City.objects.values_list("geonameid", "slug")) == slugs


def test_search_text_keeps_latin_names_only():
    text = geonames.build_search_text(
        "München",
        "Muenchen",
        ["Munich", "Мюнхен", "慕尼黑", "Monaco di Baviera"],
        "Bavaria",
        "Germany",
    )
    assert text.split(" | ") == [
        "munchen",
        "muenchen",
        "bavaria",
        "germany",
        "munich",
        "monaco di baviera",
    ]


# --- weekends


def test_parse_and_format_days():
    assert parse_days("fri, sat") == [5, 6]
    assert format_days([7, 5]) == "fri,sun"
    for bad in ["", "funday", "sat,sat"]:
        with pytest.raises(ValueError):
            parse_days(bad)


def test_every_country_has_a_weekend_row():
    countries = Country.objects.count()
    assert WeekendRule.objects.filter(region=None).count() == countries


@pytest.mark.parametrize(
    ("name", "country", "weekend"),
    [
        ("London", "GB", (6, 7)),
        ("Riyadh", "SA", (5, 6)),
        ("Dubai", "AE", (6, 7)),
        ("Sharjah", "AE", (5, 6, 7)),  # region rule
        ("Kuala Lumpur", "MY", (6, 7)),
        ("Kota Bharu", "MY", (5, 6)),  # Kelantan
        ("Alor Setar", "MY", (5, 6)),  # Kedah
        ("Johor Bahru", "MY", (6, 7)),  # Johor returned to Sat-Sun in 2025
        ("Bandar Seri Begawan", "BN", (5, 7)),
        ("Tehran", "IR", (5,)),
    ],
)
def test_weekend_for_city(name, country, weekend):
    assert weekend_for(city(name, country)) == weekend


def test_weekend_falls_back_to_saturday_sunday():
    london = city("London", "GB")
    WeekendRule.objects.filter(country_id="GB").delete()
    assert weekend_for(london) == DEFAULT_WEEKEND


def test_per_city_override_wins():
    friday = date(2027, 1, 15)
    assert not is_weekend(friday, (6, 7))
    assert is_weekend(friday, (6, 7), override=(5, 6))


def test_weekend_loader_rejects_bad_rows(tmp_path):
    bad = tmp_path / "weekends.csv"
    bad.write_text(
        "country_code,country,region_code,region_name,weekend,status,source_url,checked_on,notes\n"
        "GB,United Kingdom,,,sat,sun?,default,https://example.org,2026-12-04,\n",
        encoding="utf-8",
    )
    with pytest.raises(DataError, match="line 2"):
        load_weekends(bad)


# --- top cities


def test_top_cities_loaded():
    assert city("London", "GB").page_rank == 1
    assert city("London", "GB").pair_rank == 1
    assert city("Adelaide", "AU").pair_rank is None  # rank 100+: city page only


def test_top_cities_rejects_wrong_country(tmp_path):
    bad = tmp_path / "top.csv"
    bad.write_text(
        "page_rank,pair_rank,geonameid,name,region,country_code,population,timezone,slug,"
        "short_code,reason\n"
        f"1,1,{city('London', 'GB').geonameid},London,,FR,0,Europe/London,,,hub\n",
        encoding="utf-8",
    )
    with pytest.raises(DataError, match="is in GB"):
        load_top_cities(bad)


def test_real_top_cities_file_has_300_rows_and_100_pairs():
    path = Path(settings.DATA_DIR) / "top_cities.csv"
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(line for line in fh if not line.startswith("#")))
    assert len(rows) == 300
    assert sum(1 for r in rows if r["pair_rank"]) == 100
    assert len({r["geonameid"] for r in rows}) == 300


# --- abbreviations


def test_ambiguous_abbreviations_have_one_primary():
    ist = ZoneAbbreviation.objects.filter(slug="ist")
    assert ist.count() == 3
    assert ist.get(is_primary=True).zone == "Asia/Kolkata"
    assert ZoneAbbreviation.objects.get(slug="cst", is_primary=True).zone == "America/Chicago"
    assert ZoneAbbreviation.objects.get(slug="bst", is_primary=True).name == "British Summer Time"


def test_ast_meanings_are_shared_and_labelled():
    ast = ZoneAbbreviation.objects.filter(slug="ast").order_by("utc_offset_minutes")
    assert [a.label for a in ast] == ["AST (UTC−4) – Atlantic", "AST (UTC+3) – Arabia"]
    assert all(a.is_shared and not a.is_primary for a in ast)


@pytest.mark.parametrize(
    ("slug", "name", "label"),
    [
        ("ist", "India Standard Time", "IST (UTC+5:30) – India"),
        ("ist", "Irish Standard Time", "IST (UTC+1) – Irish"),
        ("bst", "British Summer Time", "BST (UTC+1) – British"),
        ("cst", "China Standard Time", "CST (UTC+8) – China"),
        ("nst", "Newfoundland Standard Time", "NST (UTC−3:30) – Newfoundland"),
        ("et", "Eastern Time", "ET – Eastern"),
    ],
)
def test_abbreviation_labels(slug, name, label):
    assert ZoneAbbreviation.objects.get(slug=slug, name=name).label == label


def test_abbreviation_loader_rejects_mixed_shared_and_primary(tmp_path):
    bad = tmp_path / "abbr.csv"
    bad.write_text(
        "abbr,name,kind,utc_offset,zone,primary,used_in,notes\n"
        "AST,Atlantic Standard Time,standard,-04:00,America/Halifax,yes,,\n"
        "AST,Arabia Standard Time,standard,+03:00,Asia/Riyadh,shared,,\n",
        encoding="utf-8",
    )
    with pytest.raises(DataError, match="mixes shared"):
        load_abbreviations(bad)


def test_abbreviation_pairs_loaded():
    assert AbbreviationPair.objects.count() == 204
    assert AbbreviationPair.objects.filter(from_slug="pst", to_slug="ist").exists()
    assert AbbreviationPair.objects.filter(from_slug="ist", to_slug="pst").exists()


def test_abbreviation_loader_rejects_wrong_offset(tmp_path):
    bad = tmp_path / "abbr.csv"
    bad.write_text(
        "abbr,name,kind,utc_offset,zone,primary,used_in,notes\n"
        "PKT,Pakistan Standard Time,standard,+05:30,Asia/Karachi,yes,Pakistan,\n",
        encoding="utf-8",
    )
    with pytest.raises(DataError, match="standard offset is 300"):
        load_abbreviations(bad)


def test_abbreviation_loader_rejects_daylight_for_zone_without_dst(tmp_path):
    bad = tmp_path / "abbr.csv"
    bad.write_text(
        "abbr,name,kind,utc_offset,zone,primary,used_in,notes\n"
        "PKST,Pakistan Summer Time,daylight,+06:00,Asia/Karachi,yes,Pakistan,\n",
        encoding="utf-8",
    )
    with pytest.raises(DataError, match="no daylight saving"):
        load_abbreviations(bad)
