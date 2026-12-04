// The planner's saved state: the city list in the page address (#london,new-york) so a
// copied link opens the same cities, and the list, clock format and per-city settings in
// local storage. City details are kept too, so a reload needs no lookup request.

const KEY = "planner.v1";
export const MAX_CITIES = 12;
const SLUG_RE = /^[a-z0-9-]{1,100}$/;

export function slugsFromHash(hash) {
  const raw = decodeURIComponent(String(hash || "").replace(/^#/, "")).toLowerCase();
  return [...new Set(raw.split(",").map((s) => s.trim()).filter((s) => SLUG_RE.test(s)))].slice(0, MAX_CITIES);
}

export function hashFor(slugs) {
  return "#" + slugs.join(",");
}

function validCfg(v) {
  return v && Number.isInteger(v.a) && Number.isInteger(v.b) && v.a >= 0 && v.b <= 24 && v.a < v.b
    && Array.isArray(v.we) && v.we.every((d) => Number.isInteger(d) && d >= 1 && d <= 7);
}

export function load() {
  let saved = {};
  try {
    saved = JSON.parse(localStorage.getItem(KEY) || "{}") || {};
  } catch {
    saved = {};
  }
  const cfg = {};
  if (saved.cfg && typeof saved.cfg === "object") {
    for (const [k, v] of Object.entries(saved.cfg)) if (SLUG_RE.test(k) && validCfg(v)) cfg[k] = { a: v.a, b: v.b, we: [...new Set(v.we)] };
  }
  const cities = {};
  if (saved.cities && typeof saved.cities === "object") {
    for (const [k, v] of Object.entries(saved.cities)) if (SLUG_RE.test(k) && v && typeof v.timezone === "string" && typeof v.name === "string") cities[k] = v;
  }
  return {
    list: Array.isArray(saved.list) ? saved.list.filter((s) => SLUG_RE.test(s)).slice(0, MAX_CITIES) : [],
    fmt: saved.fmt === 24 ? 24 : 12,
    cfg,
    cities,
  };
}

export function save(st) {
  const cities = {};
  for (const k of st.list) if (st.cities[k]) cities[k] = st.cities[k];
  const cfg = {};
  for (const [k, v] of Object.entries(st.cfg)) if (st.list.includes(k)) cfg[k] = v;
  try {
    localStorage.setItem(KEY, JSON.stringify({ list: st.list, fmt: st.fmt, cfg, cities }));
  } catch {
    // Private browsing or storage full: the address still holds the list.
  }
}

/** Embedded planners (city-pair pages) keep only the clock format, not their city list. */
export function saveFormat(fmt) {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "{}") || {};
    saved.fmt = fmt;
    localStorage.setItem(KEY, JSON.stringify(saved));
  } catch {
    // Nothing to keep.
  }
}
