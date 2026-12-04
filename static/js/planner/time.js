// Time maths for the planner.
//
// Offsets come from the server's /api/zones/ data (zoneinfo with the pinned tzdata) when
// it covers the zone and instant, and from the browser's Intl API otherwise. Old phones
// carry outdated rules, so the server wins whenever it has an answer.
//
// Rules for clock-change days, the same as the server's (zones/timemath.py):
// - a skipped local time moves forward by the size of the jump (02:30 -> 03:30);
// - a repeated local time means the earlier instant.
// Both are pinned by tests/fixtures/time_cases.json, which this module must pass.

export const MIN = 6e4;
export const H = 36e5;
export const DAY = 864e5;

export const WD = ["", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]; // ISO: Monday = 1
export const WD_LONG = ["", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
export const MON = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// tz -> [{from, to, offset, tr: [[t, after], ...]}], one entry per loaded window.
const zones = new Map();

/** Load an /api/zones/ response. */
export function loadZones(json) {
  for (const [tz, z] of Object.entries(json.zones)) {
    const windows = zones.get(tz) || [];
    windows.push({ from: json.from, to: json.to, offset: z.offset, tr: z.transitions.map((x) => [x.t, x.after]) });
    zones.set(tz, windows);
  }
}

export function clearZones() {
  zones.clear();
}

function windowFor(tz, t) {
  const windows = zones.get(tz);
  if (!windows) return null;
  for (const w of windows) if (t >= w.from && t < w.to) return w;
  return null;
}

/** Whether the server's data covers [from, to) for a zone. */
export function covers(tz, from, to) {
  const windows = zones.get(tz);
  return !!windows && windows.some((w) => w.from <= from && w.to >= to);
}

const intlFormats = new Map();

/** UTC offset in minutes from the browser's own rules. */
export function browserOffset(tz, t) {
  // A plain fixed offset ("UTC-03:30", NST): no rules to look up.
  const fixed = /^UTC([+-])(\d\d):(\d\d)$/.exec(tz);
  if (fixed) return (fixed[1] === "-" ? -1 : 1) * (+fixed[2] * 60 + +fixed[3]);
  let f = intlFormats.get(tz);
  if (!f) {
    f = new Intl.DateTimeFormat("en-US", {
      timeZone: tz, hourCycle: "h23",
      year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric",
    });
    intlFormats.set(tz, f);
  }
  const p = {};
  for (const x of f.formatToParts(new Date(t))) p[x.type] = x.value;
  const wall = Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour % 24, +p.minute);
  return Math.round((wall - Math.floor(t / MIN) * MIN) / MIN);
}

/** UTC offset in minutes of a zone at an instant (ms): Asia/Kolkata -> 330. */
export function offset(tz, t) {
  const w = windowFor(tz, t);
  if (!w) return browserOffset(tz, t);
  let o = w.offset;
  for (const [at, after] of w.tr) {
    if (at > t) break;
    o = after;
  }
  return o;
}

/** Where an offset came from: "server" or "browser". */
export function source(tz, t) {
  return windowFor(tz, t) ? "server" : "browser";
}

/** Local wall-clock parts of an instant: {y, m, d, h, mi, wd (ISO), off}. */
export function parts(tz, t) {
  const off = offset(tz, t);
  const x = new Date(Math.floor(t / MIN) * MIN + off * MIN);
  return {
    y: x.getUTCFullYear(), m: x.getUTCMonth() + 1, d: x.getUTCDate(),
    h: x.getUTCHours(), mi: x.getUTCMinutes(), wd: x.getUTCDay() || 7, off,
  };
}

/** The instant (ms) of a local wall-clock time, by the rules at the top of this file. */
export function toInstant(tz, y, m, d, h = 0, mi = 0) {
  const wall = Date.UTC(y, m - 1, d, h, mi);
  const before = offset(tz, wall - DAY);
  const after = offset(tz, wall + DAY);
  const valid = [...new Set([before, after])]
    .map((o) => wall - o * MIN)
    .filter((t) => offset(tz, t) === (wall - t) / MIN);
  if (valid.length) return Math.min(...valid); // repeated: the earlier one
  return wall - before * MIN; // skipped: the offset before the jump moves it forward
}

/** The first clock change after an instant: {t, o0, o1}, or null if none within 400 days. */
export function nextChange(tz, from, horizonDays = 400) {
  const until = from + horizonDays * DAY;
  const w = windowFor(tz, from);
  if (w && w.to >= until) {
    let o0 = w.offset;
    for (const [at, after] of w.tr) {
      if (at <= from) { o0 = after; continue; }
      if (at >= until) break;
      return { t: at, o0, o1: after };
    }
    return null;
  }
  // Browser rules: step a day at a time, then narrow to the minute.
  const o0 = offset(tz, from);
  for (let i = 1; i <= horizonDays; i++) {
    const t2 = from + i * DAY;
    if (offset(tz, t2) !== o0) {
      let lo = t2 - DAY;
      let hi = t2;
      while (hi - lo > MIN) {
        const mid = Math.floor((lo + hi) / 2 / MIN) * MIN;
        if (offset(tz, mid) === o0) lo = mid;
        else hi = mid;
      }
      return { t: hi, o0, o1: offset(tz, hi) };
    }
  }
  return null;
}

// --- dates as {y, m, d}

export function addDays(o, n) {
  const x = new Date(Date.UTC(o.y, o.m - 1, o.d + n));
  return { y: x.getUTCFullYear(), m: x.getUTCMonth() + 1, d: x.getUTCDate() };
}

export const sameDay = (a, b) => a.y === b.y && a.m === b.m && a.d === b.d;
export const isoWeekday = (o) => new Date(Date.UTC(o.y, o.m - 1, o.d)).getUTCDay() || 7;
export const dayMs = (o) => Date.UTC(o.y, o.m - 1, o.d);
export const today = (tz, now = Date.now()) => {
  const p = parts(tz, now);
  return { y: p.y, m: p.m, d: p.d };
};

// --- formatting (English, no Intl: the server's offsets decide every figure)

export const pad = (n) => String(n).padStart(2, "0");

export function clock(h, mi, fmt) {
  if (fmt === 24) return `${pad(h)}:${pad(mi)}`;
  return `${h % 12 || 12}:${pad(mi)} ${h < 12 ? "am" : "pm"}`;
}

export function timeAt(tz, t, fmt) {
  const p = parts(tz, t);
  return clock(p.h, p.mi, fmt);
}

/** "Mon 7 Dec", or "Mon 7 Dec 2026" with year. */
export function dateLabel(p, year = false) {
  return `${WD[p.wd]} ${p.d} ${MON[p.m]}${year ? " " + p.y : ""}`;
}

/** 330 -> "5:30h", 60 -> "1h". */
export function hm(minutes) {
  const a = Math.abs(minutes);
  return Math.floor(a / 60) + (a % 60 ? ":" + pad(a % 60) : "") + "h";
}

/** Gap to home: "+5:30h", "−3h", "same time". */
export function diffLabel(minutes) {
  if (!minutes) return "same time";
  return (minutes > 0 ? "+" : "−") + hm(minutes);
}

/** 330 -> "UTC+5:30", -300 -> "UTC−5". */
export function utcLabel(minutes) {
  const a = Math.abs(minutes);
  return `UTC${minutes < 0 ? "−" : "+"}${Math.floor(a / 60)}${a % 60 ? ":" + pad(a % 60) : ""}`;
}
