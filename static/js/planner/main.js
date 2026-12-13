// The meeting planner: one row per city, 24 hour cells aligned to the home city (the first
// row). Ported from reference/overlap-prototype.html. The page's HTML holds every heading
// and explanation; this module draws the grid and panels into it.

import { fetchZones, lookupCities, searchCities } from "./api.js";
import { parseTyped, targetDate } from "./parse.js";
import { DEFAULT_HOURS, bestWindows, betterDay, computeDay, daySummary, status } from "./plan.js";
import { MAX_CITIES, hashFor, load, save, saveFormat, slugsFromHash } from "./store.js";
import { cleanTitle, icsPath, message, shareLinks, slotPath } from "./share.js";
import {
  DAY, H, MIN, MON, WD, addDays, clock, covers, dateLabel, dayMs, diffLabel, hm, isoWeekday,
  loadZones, offset, pad, parts, sameDay, timeAt, toInstant, today,
} from "./time.js";

const root = document.getElementById("planner");
const embedded = root?.dataset.embedded === "true";
// Phones (600px and narrower, as in site.css) get the app layout: one box for cities and
// typed times, two weeks of day pills, a bottom bar with the slot and a share sheet.
const phone = matchMedia("(max-width: 600px)");
const STRIP_DAYS = 14; // day pills: wider screens show the first 7 (site.css)
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
const json = (id) => {
  const el = $(id);
  return el ? JSON.parse(el.textContent) : null;
};

const st = {
  list: [], // city slugs; the first is home
  cities: {}, // slug -> city from the API
  cfg: {}, // slug -> {a, b, we}: only cities whose settings were changed
  fmt: 12,
  date: null, // the day shown, in the home city: {y, m, d}
  strip: null, // first day of the 7-day strip
  s: 9, // selected hours s..e (cell indexes)
  e: 9,
  week: [],
  focus: { r: 1, c: 1 }, // the grid position that takes Tab (roving tabindex)
  tzdata: "",
  usingBrowser: false,
  title: "",
};
let V = null; // the day on screen: computeDay(...)
let drag = false;
let moved = false;
let ptr = "mouse"; // the pointer of the last press in the grid: a touch tap keeps the length
let dk = null; // city open in the settings dialog

// ------------------------------------------------------------------ helpers

function track(name, params = {}) {
  // static/js/consent.js defines siteTrack only when GA4 is configured, and it sends
  // nothing until the visitor accepts analytics cookies.
  if (typeof window.siteTrack === "function") window.siteTrack(name, params);
}

function say(html) {
  $("pl-res").innerHTML = html;
}

const city = (k) => st.cities[k];
const homeKey = () => st.list[0];
const homeTz = () => city(homeKey()).timezone;
const homeName = () => city(homeKey()).name;

function cfgOf(k) {
  const c = city(k);
  return st.cfg[k] || { ...DEFAULT_HOURS, we: (c.weekend || [6, 7]).slice() };
}

function rows() {
  return st.list.map((k) => ({ key: k, name: city(k).name, tz: city(k).timezone, cfg: cfgOf(k) }));
}

function place(c) {
  return [c.region, c.country].filter(Boolean).join(", ");
}

function remember() {
  if (embedded) {
    // A city-pair page: its two cities are the page's subject, not the visitor's list.
    saveFormat(st.fmt);
    return;
  }
  save(st);
  const h = hashFor(st.list);
  if (location.hash !== h) history.replaceState(null, "", h);
}

// ------------------------------------------------------------- zone data

/** Fetch the server's offsets for every zone on screen, unless already loaded. */
async function ensureZones() {
  const tzs = [...new Set(st.list.map((k) => city(k).timezone))];
  const now = Date.now();
  const grid = [dayMs(st.strip) - 2 * DAY, dayMs(st.strip) + (STRIP_DAYS + 2) * DAY];
  const changes = [now - 2 * DAY, now + 402 * DAY];
  const from = Math.min(grid[0], changes[0]);
  const to = Math.max(grid[1], changes[1]);
  const windows = to - from <= 790 * DAY ? [[from, to]] : [grid, changes];
  for (const [a, b] of windows) {
    const missing = tzs.filter((tz) => !covers(tz, a, b));
    if (!missing.length) continue;
    try {
      const data = await fetchZones(missing, a, b);
      loadZones(data);
      st.tzdata = data.tzdata;
      st.usingBrowser = false;
    } catch (err) {
      console.warn("Zone data unavailable; using the browser's time zone rules.", err);
      st.usingBrowser = true;
    }
  }
  renderSource();
}

// Normally silent (the version is on /how-it-works/); a warning only when the planner had to
// fall back to the browser's own rules, which can be out of date on an old device.
function renderSource() {
  const el = $("pl-src");
  el.textContent = st.usingBrowser
    ? "Times are from your browser's time zone rules, because the server could not be reached."
    : "";
  el.hidden = !st.usingBrowser;
}

// ------------------------------------------------------------------- grid

// Every cell shows its hour, so 12 am and 12 pm always appear; a new day is marked by a
// date tag above its first hour instead.
function cellText(x) {
  const p = x.p;
  if (st.fmt === 24) return `<b>${pad(p.h)}</b><span>${p.mi ? ":" + pad(p.mi) : ""}</span>`;
  return `<b>${p.h % 12 || 12}${p.mi ? ":" + pad(p.mi) : ""}</b><span>${p.h < 12 ? "am" : "pm"}</span>`;
}

/** A date tag goes above the first hour of a new day, and above a first cell at midnight. */
const tagged = (x, i) => x.nd && (i > 0 || x.p.h === 0);

const SHADE = { w: "working hours", n: "night", t: "early or evening", d: "daytime" };

function render() {
  V = computeDay(rows(), st.date, homeTz());
  const n = st.list.length;
  const ht = homeTz();
  const hn = homeName();
  const now = Date.now();
  const grid = $("pl-grid");
  const hadFocus = grid.contains(document.activeElement);
  const tab = (r, c) => (st.focus.r === r && st.focus.c === c ? "0" : "-1");

  grid.setAttribute("aria-label", `Hours of ${dateLabel({ ...st.date, wd: isoWeekday(st.date) })} in ${hn} time`);
  grid.setAttribute("aria-rowcount", String(n + 1));
  // The day and home city, above the city names (the grid's own label says the same).
  const hd = parts(ht, V.t0);
  $("pl-gcorner").innerHTML = `<b>${WD[hd.wd]} ${hd.d} ${MON[hd.m]}</b><span>${esc(hn)} time</span>`;
  $("pl-gdate").textContent = `${WD[hd.wd]} ${hd.d} ${MON[hd.m]}`;
  $("pl-count").textContent = `${n} of ${MAX_CITIES}`;
  let h = `<div role="row" class="rw"><div role="columnheader" class="lab hd0" data-r="0" data-c="0" tabindex="${tab(0, 0)}"><b>Fit</b><span class="sub">in working hours</span></div>`;
  h += V.score.map((s, i) => {
    const label = `${timeAt(ht, V.t0 + i * H, st.fmt)} ${hn}: ${s} of ${n} in working hours`;
    return `<div role="columnheader" class="f${s === n ? " all" : ""}" data-i="${i}" data-r="0" data-c="${i + 1}" tabindex="${tab(0, i + 1)}" aria-selected="false"><i style="height:${Math.round((s / n) * 100)}%"></i><span aria-hidden="true">${s}/${n}</span><span class="sr-only">${esc(label)}</span></div>`;
  }).join("");
  h += "</div>";

  V.rows.forEach((r, ri) => {
    const c = city(r.key);
    const p = parts(r.tz, now);
    const df = offset(r.tz, now) - offset(ht, now);
    const ri1 = ri + 1;
    h += `<div role="row" class="rw"><div role="rowheader" class="lab"><button type="button" class="nm" data-k="${esc(r.key)}" data-r="${ri1}" data-c="0" tabindex="${tab(ri1, 0)}" aria-haspopup="dialog" title="${esc(place(c))}"><span class="nl"><b>${esc(r.name)}</b><span class="pill${ri ? "" : " hm"}">${ri ? esc(diffLabel(df)) : "Home"}</span></span><span class="sub num nw">${esc(timeAt(r.tz, now, st.fmt))} ${WD[p.wd]} now</span><span class="sub num st"></span><span class="sr-only">, settings</span></button>${rowActions(r, ri)}</div>`;
    h += r.cells.map((x, i) => {
      const label = `${dateLabel(x.p)}, ${clock(x.p.h, x.p.mi, st.fmt)}, ${x.we ? "weekend, " : ""}${SHADE[x.cls]}`;
      const tag = tagged(x, i) ? `<span class="dtag${i === 23 ? " end" : ""}" aria-hidden="true">${WD[x.p.wd]} ${x.p.d} ${MON[x.p.m]}</span>` : "";
      return `<div role="gridcell" class="c ${x.cls}${x.we ? " we" : ""}${tag ? " nd" : ""}" data-i="${i}" data-r="${ri1}" data-c="${i + 1}" tabindex="${tab(ri1, i + 1)}" aria-selected="false">${tag}<span class="v" aria-hidden="true">${cellText(x)}</span><span class="sr-only">${esc(label)}</span></div>`;
    }).join("");
    h += "</div>";
  });
  h += `<div class="sel" id="pl-sel" aria-hidden="true"></div>`;
  const ni = (now - V.t0) / H;
  if (ni >= 0 && ni < 24) {
    // Give both grid lines: for an absolutely positioned item, a missing end line means the
    // grid's far edge, not one column, and the line would land hours too late.
    const col = 2 + Math.floor(ni);
    h += `<div class="now" aria-hidden="true" style="grid-column:${col}/${col + 1};grid-row:2/${n + 2}"><i style="left:${((ni % 1) * 100).toFixed(1)}%"></i></div>`;
  }
  grid.innerHTML = h;
  placeSel();
  if (hadFocus) focusAt(st.focus.r, st.focus.c);
  renderDays();
  renderPanels();
}

// Make home and Remove beside each city's name, for the mouse and touch. They repeat the
// city dialog's buttons, which stay the way in for the keyboard and screen readers: here they
// are out of the tab order and hidden from the accessibility tree, so moving along a row does
// not read them out as part of the row's header each time.
const ICON_HOME = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 11 12 4l9 7"/><path d="M5 10v10h5v-6h4v6h5V10"/></svg>`;
const ICON_REMOVE = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true" focusable="false"><path d="M6 6l12 12M18 6 6 18"/></svg>`;

function rowActions(r, ri) {
  const home = ri ? `<button type="button" class="ra-b" data-act="home" data-k="${esc(r.key)}" tabindex="-1" title="Make ${esc(r.name)} home">${ICON_HOME}</button>` : "";
  const remove = st.list.length > 1 ? `<button type="button" class="ra-b" data-act="remove" data-k="${esc(r.key)}" tabindex="-1" title="Remove ${esc(r.name)}">${ICON_REMOVE}</button>` : "";
  return home || remove ? `<span class="ra" aria-hidden="true">${home}${remove}</span>` : "";
}

function makeHome(k) {
  st.list = [k, ...st.list.filter((x) => x !== k)];
  changed();
}

function removeCity(k) {
  if (st.list.length < 2) return;
  st.list = st.list.filter((x) => x !== k);
  changed();
}

function placeSel() {
  const el = $("pl-sel");
  if (!el) return;
  const a = Math.min(st.s, st.e);
  const b = Math.max(st.s, st.e);
  el.style.gridColumn = `${2 + a}/${3 + b}`;
  el.style.gridRow = `1/${st.list.length + 2}`;
  for (const x of $("pl-grid").querySelectorAll("[data-i]")) {
    const i = +x.dataset.i;
    x.setAttribute("aria-selected", String(i >= a && i <= b));
    if (x.classList.contains("f")) x.classList.toggle("on", i >= a && i <= b);
  }
}

function scrollToSel() {
  const sc = $("pl-sc");
  const f = sc.querySelector(`.f[data-i="${Math.min(st.s, st.e)}"]`);
  const l = sc.querySelector(".lab");
  if (!f || !l) return;
  const left = f.offsetLeft - l.offsetWidth;
  if (left < sc.scrollLeft || f.offsetLeft + f.offsetWidth > sc.scrollLeft + sc.clientWidth) {
    sc.scrollLeft = Math.max(0, left - f.offsetWidth);
  }
}

function focusAt(r, c, { scroll = true } = {}) {
  const grid = $("pl-grid");
  const el = grid.querySelector(`[data-r="${r}"][data-c="${c}"]`);
  if (!el) return;
  for (const x of grid.querySelectorAll('[tabindex="0"]')) x.tabIndex = -1;
  el.tabIndex = 0;
  st.focus = { r, c };
  el.focus({ preventScroll: !scroll });
}

function select(a, b, { scroll = false } = {}) {
  st.s = Math.max(0, Math.min(23, a));
  st.e = Math.max(0, Math.min(23, b));
  placeSel();
  renderPanels();
  if (scroll) scrollToSel();
  track("slot_selected");
}

// --------------------------------------------------------------- the week strip

function renderDays() {
  const t = today(homeTz());
  const n = st.list.length;
  st.week = [];
  let h = "";
  for (let i = 0; i < STRIP_DAYS; i++) {
    const d = addDays(st.strip, i);
    const sum = { d, ...daySummary(computeDay(rows(), d, homeTz())) };
    if (i < 7) st.week.push(sum);
    const fit = sum.max ? `${sum.max}/${n} · ${sum.hours}h` : "—";
    const fitLong = sum.max ? `${sum.max} of ${n} cities in working hours for ${sum.hours} ${sum.hours > 1 ? "hours" : "hour"}` : "no working-hours overlap";
    // The visible text is part of the button's name (WCAG 2.5.3); the rest is for screen readers.
    h += `<button type="button" data-o="${i}" aria-pressed="${sameDay(d, st.date)}"${sameDay(d, t) ? ' class="td"' : ""}><b>${WD[isoWeekday(d)]} ${d.d}${sameDay(d, t) ? '<i class="tdot" aria-hidden="true"></i>' : ""}</b><span class="sr-only"> ${MON[d.m]}${sameDay(d, t) ? ", today" : ""}:</span><small>${fit}<span class="sr-only">, ${fitLong}</span></small></button>`;
  }
  $("pl-days").innerHTML = h;
  // On a phone the pills scroll sideways: bring the chosen day into view.
  const days = $("pl-days");
  const on = days.querySelector('[aria-pressed="true"]');
  if (on && phone.matches) {
    const l = on.offsetLeft - days.offsetLeft;
    if (l < days.scrollLeft || l + on.offsetWidth > days.scrollLeft + days.clientWidth) days.scrollLeft = l - 12;
  }
  $("pl-dpick").value = `${st.date.y}-${pad(st.date.m)}-${pad(st.date.d)}`;
}

// ------------------------------------------------------------------- panels

function cityLines(tS, tE) {
  return st.list.map((k) => {
    const c = city(k);
    return `${c.name}: ${dateLabel(parts(c.timezone, tS))}, ${timeAt(c.timezone, tS, st.fmt)} – ${timeAt(c.timezone, tE, st.fmt)}`;
  });
}

function slotTimes() {
  return {
    tS: V.t0 + Math.min(st.s, st.e) * H,
    tE: V.t0 + (Math.max(st.s, st.e) + 1) * H,
  };
}

/** The slot link, the message and every share link for the selected slot. */
function shareData() {
  const { tS, tE } = slotTimes();
  const title = cleanTitle(st.title);
  const slotUrl = location.origin + slotPath(st.list, tS, (tE - tS) / 60000);
  const full = message(title, cityLines(tS, tE), slotUrl);
  const body = full.slice(full.indexOf("\n\n") + 2);
  const links = shareLinks({ title, start: tS, end: tE, body, full, icsUrl: icsPath(st.list, tS, tE, title) });
  return { slotUrl, full, links };
}

function renderShare() {
  const { links } = shareData();
  // The Selected slot panel, and the calendar and send links at the top of the grid.
  for (const a of root.querySelectorAll("#pl-share a[data-share], #pl-topshare a[data-share], #pl-shs a[data-share]")) a.href = links[a.dataset.share];
}

function renderPanels() {
  const n = st.list.length;
  const ht = homeTz();
  const hn = homeName();
  const a = Math.min(st.s, st.e);
  const b = Math.max(st.s, st.e);
  const tS = V.t0 + a * H;
  const tE = V.t0 + (b + 1) * H;
  const hp = parts(ht, tS);

  const slotTitle = `${dateLabel(hp)}, ${timeAt(ht, tS, st.fmt)} – ${timeAt(ht, tE, st.fmt)} ${hn} time`;
  $("pl-stitle").textContent = slotTitle;
  $("pl-ttitle").textContent = slotTitle;
  $("pl-slen").textContent = `${b - a + 1} h`;
  let ok = 0;
  $("pl-stab").innerHTML = V.rows.map((r) => {
    const [cls, label] = status(r, a, b);
    if (cls === "w") ok++;
    const ps = parts(r.tz, tS);
    const other = !sameDay(ps, hp) ? `<span class="dd">${WD[ps.wd]} ${ps.d}</span>` : "";
    return `<tr><th scope="row">${esc(r.name)}</th><td class="num">${esc(timeAt(r.tz, tS, st.fmt))} – ${esc(timeAt(r.tz, tE, st.fmt))}${other}</td><td><span class="chip ${cls === "we" ? "d we" : cls}">${label}</span></td></tr>`;
  }).join("");
  const all = ok === n;
  $("pl-sfit").textContent = all ? "Everyone is in working hours" : `${ok} of ${n} cities in working hours`;
  $("pl-tfit").textContent = all ? "Everyone working" : `${ok} of ${n} working`;
  $("pl-sfit").classList.toggle("all", all);
  $("pl-tfit").classList.toggle("all", all);
  renderPhone(a, b, tS, tE, all ? "Everyone working" : `${ok} of ${n} working`, all);

  renderShare();

  const { max, windows } = bestWindows(V.score);
  if (!windows.length) {
    $("pl-bnote").textContent = "No city is in working hours on this day. Try another date.";
    $("pl-best").innerHTML = "";
  } else {
    $("pl-bnote").textContent = max === n
      ? `When all ${n} cities are in working hours, in ${hn} time:`
      : `No hour fits everyone. These cover ${max} of ${n}, in ${hn} time:`;
    $("pl-best").innerHTML = windows.slice(0, 3).map(([i, j]) => {
      const s0 = V.t0 + i * H;
      const e0 = V.t0 + (j + 1) * H;
      const miss = V.rows.filter((r) => !r.cells[i].work).map((r) => `${r.name} ${timeAt(r.tz, s0, st.fmt)}${r.cells[i].we ? " (weekend)" : ""}`);
      const on = a === i && b === j;
      return `<li><button type="button" class="bt${on ? " on" : ""}" data-a="${i}" data-b="${j}" aria-pressed="${on}"><span class="bar" aria-hidden="true"></span><span class="bx"><b class="num">${esc(timeAt(ht, s0, st.fmt))} – ${esc(timeAt(ht, e0, st.fmt))}</b><span class="sub">${j - i + 1} ${j > i ? "hours" : "hour"}${miss.length ? " · outside: " + esc(miss.join(", ")) : ""}</span></span><span class="cta" aria-hidden="true">${on ? "Selected" : "Select"}</span></button></li>`;
    }).join("");
  }
  const current = st.week.find((w) => sameDay(w.d, st.date)) || daySummary(V);
  const better = betterDay(st.week, current);
  $("pl-bday").textContent = better
    ? `Better day in this week: ${WD[isoWeekday(better.d)]} ${better.d.d}, with ${better.max} of ${n} cities for ${better.hours} ${better.hours > 1 ? "hours" : "hour"}.`
    : "";
}

/** A short time for the name column: "2 pm", "2:30 pm", "14:00". */
function shortAt(tz, t) {
  const p = parts(tz, t);
  if (st.fmt === 24) return `${pad(p.h)}:${pad(p.mi)}`;
  return `${p.h % 12 || 12}${p.mi ? ":" + pad(p.mi) : ""} ${p.h < 12 ? "am" : "pm"}`;
}

// The phone layout's parts: the bar at the bottom, the share sheet's heading, the Best
// button above the grid, and each city's time in the slot under its name.
function renderPhone(a, b, tS, tE, fit, all) {
  const ht = homeTz();
  const hp = parts(ht, tS);
  const slot = `${dateLabel(hp)}, ${timeAt(ht, tS, st.fmt)} – ${timeAt(ht, tE, st.fmt)}`;
  $("pl-btitle").textContent = `${dateLabel(hp)} · ${shortAt(ht, tS)} – ${shortAt(ht, tE)}`;
  $("pl-bfit").textContent = fit;
  $("pl-bfit").classList.toggle("all", all);
  $("pl-bhome").textContent = `${homeName()} time`;
  $("pl-blen").textContent = `${b - a + 1} h`;
  $("pl-shs-slot").textContent = `${slot} ${homeName()} time`;
  const { max } = bestWindows(V.score);
  $("pl-gbestn").textContent = max ? ` · ${max}/${st.list.length}` : "";
  $("pl-gbest").disabled = !max;
  const names = $("pl-grid").querySelectorAll(".nm .st");
  V.rows.forEach((r, i) => {
    if (!names[i]) return;
    const p = parts(r.tz, tS);
    names[i].textContent = shortAt(r.tz, tS) + (sameDay(p, hp) ? "" : ` ${WD[p.wd]}`);
  });
}

async function changed() {
  remember();
  await ensureZones();
  render();
}

// ------------------------------------------------------------ grid events

const grid = $("pl-grid");
grid.addEventListener("pointerdown", (e) => {
  ptr = e.pointerType;
  if (e.pointerType !== "mouse" || e.button !== 0) return;
  const c = e.target.closest("[data-i]");
  if (!c) return;
  drag = true;
  moved = false;
  st.s = st.e = +c.dataset.i;
  placeSel();
  e.preventDefault(); // no text selection while dragging; that also stops the focus move
  focusAt(+c.dataset.r, +c.dataset.c, { scroll: false });
});
addEventListener("pointermove", (e) => {
  if (!drag) return;
  const el = document.elementFromPoint(e.clientX, e.clientY);
  const c = el && el.closest ? el.closest("#pl-grid [data-i]") : null;
  if (c && +c.dataset.i !== st.e) {
    st.e = +c.dataset.i;
    moved = true;
    placeSel();
  }
});
addEventListener("pointerup", () => {
  if (!drag) return;
  drag = false;
  select(Math.min(st.s, st.e), Math.max(st.s, st.e));
});
grid.addEventListener("click", (e) => {
  const act = e.target.closest(".ra-b");
  if (act) {
    if (act.dataset.act === "home") makeHome(act.dataset.k);
    else removeCity(act.dataset.k);
    return;
  }
  const nm = e.target.closest(".nm");
  if (nm) {
    openDlg(nm.dataset.k);
    return;
  }
  const c = e.target.closest("[data-i]");
  if (!c) return;
  st.focus = { r: +c.dataset.r, c: +c.dataset.c };
  if (moved) {
    moved = false;
    return;
  }
  const i = +c.dataset.i;
  if (ptr === "touch" || ptr === "pen") {
    // No dragging on a touch screen (a drag scrolls the hours): a tap moves the slot there
    // and keeps its length, which the bottom bar's − and + change.
    const len = Math.abs(st.e - st.s);
    const s0 = Math.min(i, 23 - len);
    select(s0, s0 + len);
  } else {
    select(i, i);
  }
  ptr = "mouse";
});
grid.addEventListener("focusin", (e) => {
  const el = e.target.closest("[data-r]");
  if (el) st.focus = { r: +el.dataset.r, c: +el.dataset.c };
});
grid.addEventListener("keydown", (e) => {
  const el = e.target.closest("[data-r]");
  if (!el) return;
  const r = +el.dataset.r;
  const c = +el.dataset.c;
  const lastRow = st.list.length;
  let nr = r;
  let nc = c;
  switch (e.key) {
    case "ArrowRight": nc = Math.min(24, c + 1); break;
    case "ArrowLeft": nc = Math.max(0, c - 1); break;
    case "ArrowDown": nr = Math.min(lastRow, r + 1); break;
    case "ArrowUp": nr = Math.max(0, r - 1); break;
    case "Home": nc = 0; if (e.ctrlKey) nr = 0; break;
    case "End": nc = 24; if (e.ctrlKey) nr = lastRow; break;
    case "Enter":
    case " ":
      if (c > 0) {
        e.preventDefault();
        select(c - 1, c - 1);
      }
      return; // on a city name, the button's own click opens its settings
    default:
      return;
  }
  e.preventDefault();
  if (e.shiftKey && (e.key === "ArrowRight" || e.key === "ArrowLeft") && c > 0) {
    // Shift+arrows stretch the selection from its start.
    st.e = Math.max(st.s, Math.min(23, st.e + (e.key === "ArrowRight" ? 1 : -1)));
    nc = st.e + 1;
    select(st.s, st.e);
  } else if (nc > 0 && nc !== c) {
    select(nc - 1, nc - 1);
  }
  focusAt(nr, nc);
});

// ------------------------------------------------------------ other controls

$("pl-days").addEventListener("click", async (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  st.date = addDays(st.strip, +b.dataset.o);
  render();
});
async function shiftWeek(n) {
  st.strip = addDays(st.strip, n);
  st.date = addDays(st.date, n);
  await ensureZones();
  render();
}
$("pl-prev").addEventListener("click", () => shiftWeek(-7));
$("pl-next").addEventListener("click", () => shiftWeek(7));
// A click anywhere in the date box opens the calendar, not only on its small icon.
$("pl-dpick").addEventListener("click", (e) => {
  try {
    e.target.showPicker();
  } catch {
    // Older browsers: the icon still opens it.
  }
});
$("pl-dpick").addEventListener("change", async (e) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(e.target.value);
  if (!m || +m[1] < 1971 || +m[1] > 2099) return;
  st.date = { y: +m[1], m: +m[2], d: +m[3] };
  st.strip = st.date;
  await ensureZones();
  render();
});

// Two sets of clock-format buttons: above the grid on wide screens, in the grid's toolbar on
// phones.
function markFmt() {
  for (const b of root.querySelectorAll("[data-fmt]")) b.setAttribute("aria-pressed", String(+b.dataset.fmt === st.fmt));
}
function setFmt(f) {
  st.fmt = f;
  markFmt();
  remember();
  render();
}
for (const b of root.querySelectorAll("[data-fmt]")) b.addEventListener("click", () => setFmt(+b.dataset.fmt));
const shorter = () => {
  if (st.e > st.s) select(st.s, st.e - 1);
};
const longer = () => {
  if (st.e < 23) select(st.s, st.e + 1);
};
$("pl-lm").addEventListener("click", shorter);
$("pl-lp").addEventListener("click", longer);
$("pl-bar").addEventListener("click", (e) => {
  const b = e.target.closest("[data-len]");
  if (b) (+b.dataset.len < 0 ? shorter : longer)();
});
// Now: today's date in the home city, and the slot moved to the current hour.
$("pl-now").addEventListener("click", async () => {
  const t = today(homeTz());
  if (!sameDay(t, st.date)) {
    st.date = t;
    const o = Math.round((dayMs(t) - dayMs(st.strip)) / DAY);
    if (o < 0 || o >= STRIP_DAYS) st.strip = t;
    await ensureZones();
    render();
  }
  const len = Math.abs(st.e - st.s);
  const i = Math.max(0, Math.min(23 - len, Math.floor((Date.now() - V.t0) / H)));
  select(i, i + len, { scroll: true });
});
$("pl-gbest").addEventListener("click", () => {
  const { windows } = bestWindows(V.score);
  if (windows.length) select(windows[0][0], windows[0][1], { scroll: true });
});
// Copy buttons sit in the Selected slot panel and above the grid. They are icon buttons: on
// success the button shows "Copied" for a moment and its set's status line (.tsmsg, read out
// by screen readers) says what was copied. If the browser blocks copying, the status line
// becomes visible with the text to copy by hand.
const flashTimers = new WeakMap();
function flash(button, label) {
  const span = button.querySelector(".ibl");
  span.textContent = label;
  button.classList.add("flash");
  clearTimeout(flashTimers.get(button));
  flashTimers.set(button, setTimeout(() => {
    button.classList.remove("flash");
    span.textContent = "";
  }, 1600));
}
async function copy(text, done, msg, button, label) {
  try {
    await navigator.clipboard.writeText(text);
    msg.textContent = done;
    flash(button, label);
  } catch {
    msg.classList.add("show");
    msg.textContent = "Your browser blocked copying. Select the text below and copy it yourself.";
    msg.insertAdjacentHTML("beforeend", `<textarea class="ttl" readonly rows="4" aria-label="Text to copy">${esc(text)}</textarea>`);
  }
}
function copyAction(e) {
  const b = e.target.closest('button[data-share="copy"], button[data-share="slot_link"]');
  if (!b) return;
  const msg = e.currentTarget.querySelector(".tsmsg");
  for (const m of root.querySelectorAll(".tsmsg")) {
    m.textContent = "";
    m.classList.remove("show");
  }
  if (b.dataset.share === "copy") copy(shareData().full, "Times copied.", msg, b, "Copied");
  else copy(shareData().slotUrl, "Link to this slot copied.", msg, b, "Link copied");
}
$("pl-share").addEventListener("click", copyAction);
$("pl-topshare").addEventListener("click", copyAction);
$("pl-shs").addEventListener("click", copyAction);
// The meeting title: in the Selected slot panel, and in the share sheet on phones.
for (const id of ["pl-title", "pl-title2"]) {
  $(id).addEventListener("input", (e) => {
    st.title = e.target.value;
    for (const other of ["pl-title", "pl-title2"]) if (other !== id) $(other).value = st.title;
    renderShare();
  });
}
function trackShare(e) {
  const el = e.target.closest("[data-share]");
  if (!el) return;
  const method = el.dataset.share;
  track("share_clicked", { method });
  if (["google", "outlook", "outlook_work"].includes(method)) track("calendar_link_clicked", { method });
  if (method === "ics") track("ics_downloaded");
}
$("pl-share").addEventListener("click", trackShare);
$("pl-topshare").addEventListener("click", trackShare);
$("pl-shs").addEventListener("click", trackShare);
$("pl-best").addEventListener("click", (e) => {
  const b = e.target.closest(".bt");
  if (b) select(+b.dataset.a, +b.dataset.b, { scroll: true });
});

// ------------------------------------------------------------ add a city

const aq = $("pl-addq");
const sg = $("pl-sug");
const sbox = $("pl-sugbox");
const smsg = $("pl-sugmsg");
let sugL = [];
let sugI = 0;
let sugSeq = 0;
let sugTimer = null;

function hideSug() {
  sbox.hidden = true;
  aq.setAttribute("aria-expanded", "false");
  aq.removeAttribute("aria-activedescendant");
}

function markSug() {
  sg.querySelectorAll("[role=option]").forEach((o, i) => o.setAttribute("aria-selected", String(i === sugI)));
  if (sugL.length) aq.setAttribute("aria-activedescendant", `pl-sug-${sugI}`);
}

function suggestionHtml(c, i) {
  const now = Date.now();
  const gap = diffLabel(offset(c.timezone, now) - offset(homeTz(), now));
  const where = c.via ? c.via : place(c);
  return `<div role="option" id="pl-sug-${i}" data-n="${i}" aria-selected="${i === 0}"><span>${esc(c.name)} <span class="sub">${esc(where)}</span></span><span class="num sub">${esc(timeAt(c.timezone, now, st.fmt))} · ${esc(gap)}</span></div>`;
}

// On a phone the add box also takes typed times ("3pm Dubai"): its one suggestion converts.
const typedTime = (q) => phone.matches && parseTyped(q).ok;

async function showSug() {
  const q = aq.value.trim();
  const seq = ++sugSeq;
  if (q.length < 2) {
    hideSug();
    return;
  }
  if (typedTime(q)) {
    sugL = [];
    sugI = 0;
    sg.innerHTML = `<div role="option" id="pl-sug-0" data-conv="1" aria-selected="true"><span>Convert <b>${esc(q)}</b></span><span class="sub">Enter</span></div>`;
    smsg.hidden = true;
    sbox.hidden = false;
    aq.setAttribute("aria-expanded", "true");
    aq.setAttribute("aria-activedescendant", "pl-sug-0");
    return;
  }
  let found;
  try {
    found = await searchCities(q, 8);
  } catch {
    found = null;
  }
  if (seq !== sugSeq) return; // a newer keystroke won
  sugL = (found || []).filter((c) => !st.list.includes(c.slug));
  sugI = 0;
  sg.innerHTML = sugL.map(suggestionHtml).join("");
  smsg.textContent = found === null
    ? "Search is unavailable right now. Try again in a moment."
    : sugL.length ? "" : "No match. Try a city, or a zone like PST or GMT.";
  smsg.hidden = !smsg.textContent;
  sbox.hidden = false;
  aq.setAttribute("aria-expanded", String(sugL.length > 0));
  markSug();
}

function rememberCity(c) {
  st.cities[c.slug] = c;
}

async function addCity(c, { quiet = false } = {}) {
  if (!c || st.list.includes(c.slug)) return true;
  if (st.list.length >= MAX_CITIES) {
    say(`You can compare up to ${MAX_CITIES} cities.`);
    return false;
  }
  rememberCity(c);
  st.list.push(c.slug);
  aq.value = "";
  hideSug();
  await changed();
  if (!quiet) say(`Added <b>${esc(c.name)}</b>.`);
  track("city_added", { city: c.slug });
  return true;
}

aq.addEventListener("input", () => {
  clearTimeout(sugTimer);
  sugTimer = setTimeout(showSug, 150);
});
aq.addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    if (!sugL.length) return;
    e.preventDefault();
    sugI = (sugI + (e.key === "ArrowDown" ? 1 : -1) + sugL.length) % sugL.length;
    markSug();
  } else if (e.key === "Enter") {
    e.preventDefault();
    if (typedTime(aq.value.trim())) convertFromAdd();
    else if (!sbox.hidden && sugL[sugI]) addCity(sugL[sugI]);
  } else if (e.key === "Escape") {
    hideSug();
  }
});
sg.addEventListener("click", (e) => {
  const o = e.target.closest("[role=option]");
  if (!o) return;
  if (o.dataset.conv) convertFromAdd();
  else addCity(sugL[+o.dataset.n]);
});
function convertFromAdd() {
  const q = aq.value.trim();
  aq.value = "";
  hideSug();
  aq.blur(); // put the phone's keyboard away to show the answer
  convert(q);
}
document.addEventListener("pointerdown", (e) => {
  if (!e.target.closest(".add")) hideSug();
});

// ------------------------------------------------------------ typed times

async function convert(input = $("pl-ask").value) {
  const parsed = parseTyped(input);
  if (!parsed.ok) {
    say(parsed.error === "bad-time" ? "That is not a valid time." : "Type a time and a city, like 3pm Dubai.");
    return;
  }
  let c = city(homeKey());
  if (parsed.place) {
    const known = st.list.map(city).find((x) => x.name.toLowerCase() === parsed.place || x.slug === parsed.place);
    if (known) {
      c = known;
    } else {
      let found;
      try {
        found = await searchCities(parsed.place, 1);
      } catch {
        say("City search is unavailable right now. Try again in a moment.");
        return;
      }
      if (!found.length) {
        say(`No city found for “${esc(parsed.place)}”.`);
        return;
      }
      c = found[0];
      if (!st.list.includes(c.slug) && !(await addCity(c, { quiet: true }))) return;
    }
  }
  const tz = c.timezone;
  const tp = parts(tz, Date.now());
  const day = targetDate(parsed, tp, tp.wd);
  // Load the zones for that week before converting, so the server's rules decide.
  st.strip = day;
  await ensureZones();
  const t = toInstant(tz, day.y, day.m, day.d, parsed.h, parsed.mi);
  const hp = parts(homeTz(), t);
  st.date = { y: hp.y, m: hp.m, d: hp.d };
  st.strip = st.date;
  await ensureZones();
  const t0 = toInstant(homeTz(), hp.y, hp.m, hp.d, 0, 0);
  const i = Math.max(0, Math.min(23, Math.floor((t - t0) / H)));
  st.s = st.e = i;
  st.focus = { r: 1, c: i + 1 };
  render();
  scrollToSel();
  const others = st.list.filter((k) => k !== c.slug).map((k) => `${esc(timeAt(city(k).timezone, t, st.fmt))} ${esc(city(k).name)}`);
  say(`<b>${esc(timeAt(tz, t, st.fmt))} ${esc(c.name)}</b>, ${esc(dateLabel(parts(tz, t)))}${others.length ? " = " + others.join(" · ") : ""}`);
  track("typed_time_converted");
}
$("pl-askf").addEventListener("submit", (e) => {
  e.preventDefault();
  convert();
});

// ------------------------------------------------------------ city settings

const dlg = $("pl-dlg");
const hourLabel = (h) => (st.fmt === 24 ? `${pad(h % 24)}:00` : `${h % 12 || 12} ${h % 24 < 12 ? "am" : "pm"}`);

function openDlg(k) {
  dk = k;
  const c = city(k);
  const cf = cfgOf(k);
  const i = st.list.indexOf(k);
  $("pl-dt").textContent = c.name;
  $("pl-dz").textContent = [place(c), c.timezone.replace(/_/g, " ")].filter(Boolean).join(" · ");
  $("pl-wa").innerHTML = Array.from({ length: 24 }, (_, h) => `<option value="${h}">${hourLabel(h)}</option>`).join("");
  $("pl-wb").innerHTML = Array.from({ length: 24 }, (_, h) => `<option value="${h + 1}">${h + 1 === 24 ? "midnight" : hourLabel(h + 1)}</option>`).join("");
  $("pl-wa").value = String(cf.a);
  $("pl-wb").value = String(cf.b);
  renderWeekdays();
  const usual = (c.weekend || [6, 7]).map((d) => WD[d]).join(", ");
  $("pl-wnote").textContent = c.country_code ? `Usual weekend in ${c.country}: ${usual}.` : "";
  $("pl-dh").hidden = i === 0;
  $("pl-du").hidden = i < 2;
  $("pl-dr").hidden = st.list.length < 2;
  dlg.showModal();
}

function renderWeekdays() {
  const cf = cfgOf(dk);
  $("pl-wkd").innerHTML = [1, 2, 3, 4, 5, 6, 7].map((d) => `<button type="button" data-d="${d}" aria-pressed="${cf.we.includes(d)}">${WD[d]}</button>`).join("");
}

function setCfg(fn) {
  const cf = cfgOf(dk);
  fn(cf);
  st.cfg[dk] = cf;
  changed();
}

$("pl-wa").addEventListener("change", () => setCfg((cf) => {
  cf.a = +$("pl-wa").value;
  if (cf.b <= cf.a) {
    cf.b = cf.a + 1;
    $("pl-wb").value = String(cf.b);
  }
}));
$("pl-wb").addEventListener("change", () => setCfg((cf) => {
  cf.b = +$("pl-wb").value;
  if (cf.a >= cf.b) {
    cf.a = cf.b - 1;
    $("pl-wa").value = String(cf.a);
  }
}));
$("pl-wkd").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  const d = +b.dataset.d;
  setCfg((cf) => {
    cf.we = cf.we.includes(d) ? cf.we.filter((x) => x !== d) : cf.we.concat(d).sort();
  });
  b.setAttribute("aria-pressed", String(cfgOf(dk).we.includes(d)));
});
$("pl-dh").addEventListener("click", () => {
  dlg.close();
  makeHome(dk);
});
$("pl-du").addEventListener("click", () => {
  const i = st.list.indexOf(dk);
  if (i > 1) {
    [st.list[i - 1], st.list[i]] = [st.list[i], st.list[i - 1]];
    changed();
    $("pl-du").hidden = i - 1 < 2;
  }
});
$("pl-dr").addEventListener("click", () => {
  if (st.list.length < 2) return;
  dlg.close();
  removeCity(dk);
});
$("pl-done").addEventListener("click", () => dlg.close());
dlg.addEventListener("click", (e) => {
  if (e.target === dlg) dlg.close();
});

// ------------------------------------------------------------ start

async function resolve(slugs, tz = "") {
  const unknown = slugs.filter((s) => !st.cities[s]);
  if (!unknown.length && !tz) return null;
  try {
    const data = await lookupCities(unknown, tz);
    for (const c of data.results) rememberCity(c);
    return data;
  } catch {
    return null;
  }
}

async function defaultList(defaults) {
  let tz = "";
  try {
    tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
  } catch {
    tz = "";
  }
  const data = tz ? await resolve([], tz) : null;
  const list = [];
  const zonesUsed = new Set();
  if (data && data.tz_city && data.tz_city.slug) {
    rememberCity(data.tz_city);
    list.push(data.tz_city.slug);
    zonesUsed.add(data.tz_city.timezone);
  }
  for (const k of defaults) {
    if (list.length >= 5) break;
    const c = st.cities[k];
    if (c && !zonesUsed.has(c.timezone)) {
      list.push(k);
      zonesUsed.add(c.timezone);
    }
  }
  return list;
}

async function start() {
  for (const c of json("planner-seed") || []) rememberCity(c);
  const defaults = json("planner-defaults") || [];
  const preload = json("planner-preload") || [];
  const saved = load();
  st.fmt = saved.fmt;
  st.cfg = saved.cfg;
  for (const [k, c] of Object.entries(saved.cities)) if (!st.cities[k]) st.cities[k] = c;

  const fromHash = embedded ? [] : slugsFromHash(location.hash);
  let list = fromHash.length ? fromHash : preload.length ? preload : saved.list;
  // Look up every city not in the page's seed: it refreshes details kept from a past visit.
  const stale = list.filter((s) => !(json("planner-seed") || []).some((c) => c.slug === s));
  if (stale.length) {
    for (const s of stale) delete st.cities[s];
    await resolve(stale);
    for (const [k, c] of Object.entries(saved.cities)) if (!st.cities[k] && stale.includes(k)) st.cities[k] = c;
  }
  list = list.filter((s) => st.cities[s]);
  if (!list.length) list = await defaultList(defaults);
  st.list = list.slice(0, MAX_CITIES);

  markFmt();
  // A slot link (/meeting/) opens on its date with its hours selected.
  const slot = json("planner-slot");
  st.date = slot ? parts(homeTz(), slot.start) : today(homeTz());
  if (slot) st.date = { y: st.date.y, m: st.date.m, d: st.date.d };
  st.strip = st.date;
  await ensureZones();
  const first = computeDay(rows(), st.date, homeTz());
  if (slot) {
    const a = Math.max(0, Math.min(23, Math.floor((slot.start - first.t0) / H)));
    st.s = a;
    st.e = Math.max(a, Math.min(23, Math.ceil((slot.start + slot.minutes * 60000 - first.t0) / H) - 1));
  } else {
    const best = bestWindows(first.score).windows;
    st.s = st.e = best.length ? best[0][0] : Math.max(0, Math.min(23, Math.floor((Date.now() - first.t0) / H)));
  }
  st.focus = { r: 1, c: st.s + 1 };
  render();
  remember();
  root.dataset.ready = "true";
  requestAnimationFrame(scrollToSel);
  watchPhone();

  if (!embedded) addEventListener("hashchange", async () => {
    const k = slugsFromHash(location.hash);
    if (!k.length || k.join(",") === st.list.join(",")) return;
    await resolve(k);
    const valid = k.filter((s) => st.cities[s]);
    if (!valid.length) return;
    st.list = valid;
    await changed();
  });
  setInterval(() => {
    if (!drag && !dlg.open && !grid.contains(document.activeElement)) render();
  }, 30000);
}

// The bottom bar shows while a good part of the grid is on screen, above the bar's own place,
// so on pages with more below the planner it gets out of the way; and it hides while a box
// has the keyboard.
function watchPhone() {
  const place = () => {
    aq.placeholder = phone.matches ? "Add a city, or type “3pm Dubai”" : "Add a city or a zone (PST, GMT)";
  };
  place();
  phone.addEventListener("change", place);
  const sc = $("pl-sc");
  let queued = false;
  const check = () => {
    queued = false;
    const r = sc.getBoundingClientRect();
    root.classList.toggle("bar-on", r.bottom > 200 && r.top < innerHeight * 0.75);
  };
  const soon = () => {
    if (!queued) requestAnimationFrame(check);
    queued = true;
  };
  addEventListener("scroll", soon, { passive: true });
  addEventListener("resize", soon);
  check();
  // The fade on the grid's right edge says there are more hours; at the last hour there are
  // none, and it would only half cover a slot selected there.
  const atEnd = () => sc.parentElement.classList.toggle("end", sc.scrollLeft + sc.clientWidth >= sc.scrollWidth - 2);
  sc.addEventListener("scroll", atEnd, { passive: true });
  addEventListener("resize", atEnd);
  atEnd();
  root.addEventListener("focusin", (e) => root.classList.toggle("typing", e.target.matches("input:not([type=date])")));
  root.addEventListener("focusout", () => root.classList.remove("typing"));
}

if (root) start();
