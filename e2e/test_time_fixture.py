"""The planner's JavaScript against tests/fixtures/time_cases.json, the file the server's
Python passes too. Run twice: with the server's zone data (the normal case) and with the
browser's own rules only (the fallback when /api/zones/ cannot be reached)."""

import json
from pathlib import Path

import pytest

CASES = json.loads(
    (Path(__file__).parent.parent / "tests" / "fixtures" / "time_cases.json").read_text("utf-8")
)

CHECK = """
async ({cases, mode}) => {
  const T = await import('/static/js/planner/time.js');
  T.clearZones();
  const zones = [...new Set(['utc_to_local', 'local_to_utc', 'next_transition']
    .flatMap((k) => cases[k].map((c) => c.zone)))];
  if (mode === 'server') {
    const r = await fetch(`/api/zones/?tz=${zones.join(',')}&from=2026-12-01&to=2028-02-01`);
    T.loadZones(await r.json());
  }
  const pad = (n) => String(n).padStart(2, '0');
  const fmtOff = (m) => `${m < 0 ? '-' : '+'}${pad(Math.floor(Math.abs(m) / 60))}:${pad(Math.abs(m) % 60)}`;
  const iso = (t) => new Date(t).toISOString().replace('.000Z', 'Z');
  const fails = [];
  for (const c of cases.utc_to_local) {
    const t = Date.parse(c.instant);
    const p = T.parts(c.zone, t);
    const got = {
      local: `${p.y}-${pad(p.m)}-${pad(p.d)}T${pad(p.h)}:${pad(p.mi)}`,
      offset: fmtOff(p.off), weekday: p.wd, source: T.source(c.zone, t),
    };
    const want = { local: c.local, offset: c.offset, weekday: c.weekday, source: mode };
    if (JSON.stringify(got) !== JSON.stringify(want)) fails.push({ note: c.note, got, want });
  }
  for (const c of cases.local_to_utc) {
    const [d, h] = c.local.split('T');
    const [y, m, dd] = d.split('-').map(Number);
    const [hh, mi] = h.split(':').map(Number);
    const got = iso(T.toInstant(c.zone, y, m, dd, hh, mi));
    if (got !== c.instant) fails.push({ note: c.note, got, want: c.instant });
  }
  for (const c of cases.next_transition) {
    const ch = T.nextChange(c.zone, Date.parse(c.after));
    const got = ch ? { instant: iso(ch.t), before: fmtOff(ch.o0), after: fmtOff(ch.o1) } : null;
    const want = c.instant ? { instant: c.instant, before: c.offset_before, after: c.offset_after } : null;
    if (JSON.stringify(got) !== JSON.stringify(want)) fails.push({ note: c.note, got, want });
  }
  return fails;
}
"""


@pytest.mark.parametrize("mode", ["server", "browser"])
def test_planner_js_passes_the_shared_fixture(page, server, mode):
    page.goto(f"{server}/healthz/")  # any page on the site's origin, to import the module
    fails = page.evaluate(CHECK, {"cases": CASES, "mode": mode})
    assert fails == []
