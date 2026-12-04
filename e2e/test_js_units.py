"""Unit tests of the planner's pure modules (parse.js, plan.js), run in the browser."""

import pytest


@pytest.fixture
def js(page, server):
    page.goto(f"{server}/healthz/")

    def run(module, body, arg=None):
        return page.evaluate(
            f"async (arg) => {{ const M = await import('/static/js/planner/{module}'); {body} }}",
            arg,
        )

    return run


# --- typed times


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("3pm Dubai tomorrow", {"h": 15, "mi": 0, "add": 1, "wd": None, "place": "dubai"}),
        ("noon Tokyo", {"h": 12, "mi": 0, "add": None, "wd": None, "place": "tokyo"}),
        ("14:00 NYC Mon", {"h": 14, "mi": 0, "add": None, "wd": 1, "place": "nyc"}),
        ("9:30 London Monday", {"h": 9, "mi": 30, "add": None, "wd": 1, "place": "london"}),
        (
            "3.30 p.m. in Karachi on Friday",
            {"h": 15, "mi": 30, "add": None, "wd": 5, "place": "karachi"},
        ),
        ("midnight UTC", {"h": 0, "mi": 0, "add": None, "wd": None, "place": "utc"}),
        ("12am Sydney yesterday", {"h": 0, "mi": 0, "add": -1, "wd": None, "place": "sydney"}),
        ("7 pm", {"h": 19, "mi": 0, "add": None, "wd": None, "place": ""}),
        ("at 8 in São Paulo", {"h": 8, "mi": 0, "add": None, "wd": None, "place": "são paulo"}),
    ],
)
def test_parser_reads(js, text, want):
    got = js("parse.js", "return M.parseTyped(arg);", text)
    assert got == {"ok": True, **want}


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("hello", "no-time"),
        ("", "no-time"),
        ("25:00 London", "bad-time"),
        ("13pm Paris", "bad-time"),
        ("9:75 Dubai", "bad-time"),
        ("0am Tokyo", "bad-time"),
    ],
)
def test_parser_rejects(js, text, error):
    assert js("parse.js", "return M.parseTyped(arg);", text) == {"ok": False, "error": error}


@pytest.mark.parametrize(
    ("parsed", "want"),
    [
        ({"add": None, "wd": None}, {"y": 2027, "m": 1, "d": 13}),
        ({"add": 1, "wd": None}, {"y": 2027, "m": 1, "d": 14}),
        ({"add": None, "wd": 1}, {"y": 2027, "m": 1, "d": 18}),  # next Monday
        ({"add": None, "wd": 3}, {"y": 2027, "m": 1, "d": 13}),  # today is Wednesday
    ],
)
def test_target_date(js, parsed, want):
    # Wednesday 13 January 2027
    got = js("parse.js", "return M.targetDate(arg, {y: 2027, m: 1, d: 13}, 3);", parsed)
    assert got == want


# --- weekends and the best-time finder

DAY = """
const T = await import('/static/js/planner/time.js');
const cfg = (we, a = 9, b = 17) => ({a, b, we});
const rows = arg.rows.map(([name, tz, we]) => ({key: name, name, tz, cfg: cfg(we)}));
const day = M.computeDay(rows, arg.date, rows[0].tz);
return {
  ...M.bestWindows(day.score),
  weekend: day.rows.map((r) => r.cells.filter((c) => c.we).length),
};
"""

SAT_SUN, FRI_SAT, FRI = [6, 7], [5, 6], [5]
WED = {"y": 2027, "m": 1, "d": 13}
FRIDAY = {"y": 2027, "m": 1, "d": 15}
SATURDAY = {"y": 2027, "m": 1, "d": 16}


def best(js, rows, date):
    return js("plan.js", DAY, {"rows": rows, "date": date})


def test_full_overlap(js):
    # London 9-17 and Paris 9-17 (London 8-16) overlap from 9:00 to 16:00 London time.
    got = best(js, [["London", "Europe/London", SAT_SUN], ["Paris", "Europe/Paris", SAT_SUN]], WED)
    assert (got["max"], got["windows"]) == (2, [[9, 15]])


def test_partial_overlap(js):
    # No hour has London, New York and Tokyo all at work; pairs do overlap.
    rows = [
        ["London", "Europe/London", SAT_SUN],
        ["New York", "America/New_York", SAT_SUN],
        ["Tokyo", "Asia/Tokyo", SAT_SUN],
    ]
    got = best(js, rows, WED)
    assert got["max"] == 2
    assert [14, 16] in got["windows"]  # London 14:00-17:00 = New York 9:00-12:00


def test_no_overlap(js):
    # Honolulu's working day (19:00-03:00 UTC) never meets Karachi's (04:00-12:00 UTC).
    got = best(
        js, [["Karachi", "Asia/Karachi", SAT_SUN], ["Honolulu", "Pacific/Honolulu", SAT_SUN]], WED
    )
    assert got["max"] == 1 and len(got["windows"]) == 2


def test_all_weekend_day(js):
    # Saturday is a weekend day in both London and Riyadh: nobody is at work.
    rows = [["London", "Europe/London", SAT_SUN], ["Riyadh", "Asia/Riyadh", FRI_SAT]]
    got = best(js, rows, SATURDAY)
    assert (got["max"], got["windows"]) == (0, [])


def test_country_weekends(js):
    # On a London Friday, Riyadh (Friday-Saturday) is on its weekend all day; Tehran (Friday
    # only) until its midnight, 20:30 London time; London not at all.
    rows = [
        ["London", "Europe/London", SAT_SUN],
        ["Riyadh", "Asia/Riyadh", FRI_SAT],
        ["Tehran", "Asia/Tehran", FRI],
    ]
    got = best(js, rows, FRIDAY)
    assert got["weekend"] == [0, 24, 21]
    assert got["max"] == 1  # only London works


def test_per_city_weekend_override(js):
    # London set to a Friday-Saturday weekend; Paris keeps Saturday-Sunday, which starts at
    # 23:00 London time.
    rows = [["London", "Europe/London", FRI_SAT], ["Paris", "Europe/Paris", SAT_SUN]]
    got = best(js, rows, FRIDAY)
    assert got["weekend"] == [24, 1]
    assert got["max"] == 1


def test_working_hours_need_the_whole_hour(js):
    # Kolkata (+5:30) 9:00-17:00: London's 4:00 cell is Kolkata 9:30-10:30, which counts;
    # London's 11:00 cell is Kolkata 16:30-17:30, which does not.
    body = """
    const rows = [{key: 'l', name: 'London', tz: 'Europe/London', cfg: {a: 9, b: 17, we: [6, 7]}},
                  {key: 'k', name: 'Kolkata', tz: 'Asia/Kolkata', cfg: {a: 9, b: 17, we: [6, 7]}}];
    const day = M.computeDay(rows, arg, 'Europe/London');
    return day.rows[1].cells.map((c) => c.work);
    """
    work = js("plan.js", body, WED)
    assert [i for i, w in enumerate(work) if w] == [4, 5, 6, 7, 8, 9, 10]
