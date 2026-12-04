// Links for the share and schedule panel. Formats checked on 5 December 2026; they are not
// official APIs and change from time to time (see docs/decisions.md).

export const TITLE_MAX = 100;
export const DEFAULT_TITLE = "Meeting";

const enc = encodeURIComponent;
const pad = (n) => String(n).padStart(2, "0");

/** 20261207T090000Z: Google Calendar and .ics style. */
export function stamp(ms) {
  return new Date(ms).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
}

/** 2026-12-07T09:00:00Z: Outlook style. */
export function isoUtc(ms) {
  return new Date(ms).toISOString().replace(/\.\d{3}Z$/, "Z");
}

/** 2026-12-07T09:00Z: the .ics endpoint's style. */
export function isoMinute(ms) {
  return new Date(ms).toISOString().slice(0, 16) + "Z";
}

export function cleanTitle(title) {
  const t = String(title || "").replace(/[\u0000-\u001f\u007f]/g, " ").replace(/\s+/g, " ").trim();
  return (t || DEFAULT_TITLE).slice(0, TITLE_MAX);
}

/** /meeting/?c=karachi,london&d=2026-12-07&t=09:00Z&len=60 (date and time in UTC). */
export function slotPath(slugs, start, minutes) {
  const d = new Date(start);
  const day = `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
  const time = `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}Z`;
  return `/meeting/?c=${slugs.map(enc).join(",")}&d=${day}&t=${enc(time)}&len=${minutes}`;
}

export function icsPath(slugs, start, end, title) {
  return `/ics/?start=${enc(isoMinute(start))}&end=${enc(isoMinute(end))}&title=${enc(cleanTitle(title))}&c=${slugs.map(enc).join(",")}`;
}

/** The message every link carries: the title, each city's local time, and the slot link. */
export function message(title, cityLines, slotUrl) {
  return `${cleanTitle(title)}\n\n${cityLines.join("\n")}\n\nEvery time zone: ${slotUrl}`;
}

/**
 * Every share action's link. `text` is message(...) without the title line (calendars and
 * emails have their own title field).
 */
export function shareLinks({ title, start, end, body, full, icsUrl }) {
  const t = cleanTitle(title);
  const outlook = (host) =>
    `https://${host}/calendar/0/action/compose?rru=addevent&subject=${enc(t)}&startdt=${enc(isoUtc(start))}&enddt=${enc(isoUtc(end))}&body=${enc(body)}`;
  return {
    google: `https://calendar.google.com/calendar/render?action=TEMPLATE&text=${enc(t)}&dates=${stamp(start)}/${stamp(end)}&details=${enc(body)}`,
    outlook: outlook("outlook.live.com"),
    outlook_work: outlook("outlook.office.com"),
    ics: icsUrl,
    gmail: `https://mail.google.com/mail/?view=cm&fs=1&su=${enc(t)}&body=${enc(body)}`,
    email: `mailto:?subject=${enc(t)}&body=${enc(body)}`,
    whatsapp: `https://wa.me/?text=${enc(full)}`,
  };
}
