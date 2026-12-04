// The planner's day model and best-time finder. Pure functions: no DOM, no requests.
//
// A row is {key, name, tz, cfg: {a, b, we}}: working hours from a to b (local hours, b may
// be 24) and weekend days as ISO weekdays (Monday = 1). An hour cell counts as working when
// it is not a weekend day and the whole hour lies inside the working hours.

import { H, parts, toInstant } from "./time.js";

export const DEFAULT_HOURS = { a: 9, b: 17 };

/** Night before 6:00 and from 22:00; early or evening before 8:00 and from 18:00. */
export function shade(localHour) {
  if (localHour < 6 || localHour >= 22) return "n";
  if (localHour < 8 || localHour >= 18) return "t";
  return "d";
}

export function isWeekend(wd, cfg) {
  return cfg.we.includes(wd);
}

/** The 24 hours of a home-city day, for every row. */
export function computeDay(rows, date, homeTz) {
  const t0 = toInstant(homeTz, date.y, date.m, date.d, 0, 0);
  const out = rows.map((row) => {
    const cells = [];
    let prev = "";
    for (let i = 0; i < 24; i++) {
      const t = t0 + i * H;
      const p = parts(row.tz, t);
      const key = `${p.y}-${p.m}-${p.d}`;
      const lh = p.h + p.mi / 60;
      const we = isWeekend(p.wd, row.cfg);
      const work = !we && lh >= row.cfg.a && lh + 1 <= row.cfg.b;
      cells.push({ t, p, lh, we, work, cls: work ? "w" : shade(lh), nd: key !== prev });
      prev = key;
    }
    return { ...row, cells };
  });
  const score = [];
  for (let i = 0; i < 24; i++) score.push(out.filter((r) => r.cells[i].work).length);
  return { t0, rows: out, score };
}

/** Runs of hours with the highest score, longest first: {max, windows: [[i, j], ...]}. */
export function bestWindows(score) {
  const max = Math.max(0, ...score);
  const windows = [];
  if (!max) return { max, windows };
  for (let i = 0; i < score.length; i++) {
    if (score[i] === max && (i === 0 || score[i - 1] !== max)) {
      let j = i;
      while (j < score.length - 1 && score[j + 1] === max) j++;
      windows.push([i, j]);
    }
  }
  windows.sort((x, y) => (y[1] - y[0]) - (x[1] - x[0]) || x[0] - y[0]);
  return { max, windows };
}

/** How one row stands over hours a..b: [class, label]. */
export function status(row, a, b) {
  const cells = row.cells.slice(a, b + 1);
  if (cells.some((x) => x.we)) return ["we", "Weekend"];
  if (cells.every((x) => x.work)) return ["w", "Working"];
  if (cells.some((x) => x.cls === "n")) return ["n", "Night"];
  return ["t", cells[0].lh < row.cfg.a ? "Early" : "After hours"];
}

/** Summary of one day for the week strip: most cities in working hours, and for how long. */
export function daySummary(day) {
  const max = Math.max(0, ...day.score);
  return { max, hours: max ? day.score.filter((s) => s === max).length : 0 };
}

/** A better day in the week than the current one, or null. */
export function betterDay(week, current) {
  const best = week.slice().sort((x, y) => y.max - x.max || y.hours - x.hours)[0];
  if (!best || best === current) return null;
  if (best.max > current.max || (best.max === current.max && best.hours > current.hours)) return best;
  return null;
}
