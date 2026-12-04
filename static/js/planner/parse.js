// The typed-time parser: "3pm Dubai tomorrow", "noon Tokyo", "14:00 NYC Mon".
// Pure: it splits the text into a time, a day and a place; the planner looks the place up.

import { addDays } from "./time.js";

const DAY_WORDS = {
  today: 0, tonight: 0, tomorrow: 1, tmrw: 1, tmr: 1, yesterday: -1,
  monday: "1", mon: "1", tuesday: "2", tues: "2", tue: "2",
  wednesday: "3", weds: "3", wed: "3", thursday: "4", thurs: "4", thur: "4", thu: "4",
  friday: "5", fri: "5", saturday: "6", sat: "6", sunday: "7", sun: "7",
};
const DAY_RE = new RegExp(`\\b(${Object.keys(DAY_WORDS).join("|")})\\b`);
const TIME_RE = /(?<![\d:.])(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?(?![\d])/;
const FILLER_RE = /\b(at|in|on|time|for|next|this|the|o'?clock)\b/g;

/**
 * -> {ok: true, h, mi, add, wd, place}: add is a day offset (0 today, 1 tomorrow) and wd an
 *    ISO weekday; at most one is set, and neither means today. place may be "" (home city).
 * -> {ok: false, error: "no-time" | "bad-time"}
 */
export function parseTyped(text) {
  let q = String(text || "").toLowerCase().normalize("NFKC")
    .replace(/\bnoon\b/, "12pm").replace(/\bmidday\b/, "12pm").replace(/\bmidnight\b/, "12am");
  const m = TIME_RE.exec(q);
  if (!m) return { ok: false, error: "no-time" };

  let h = +m[1];
  const mi = +(m[2] || 0);
  const ap = (m[3] || "")[0];
  if (ap && (h < 1 || h > 12)) return { ok: false, error: "bad-time" };
  if (ap === "p" && h < 12) h += 12;
  if (ap === "a" && h === 12) h = 0;
  if (h > 23 || mi > 59) return { ok: false, error: "bad-time" };

  q = `${q.slice(0, m.index)} ${q.slice(m.index + m[0].length)}`;
  let add = null;
  let wd = null;
  const dm = DAY_RE.exec(q);
  if (dm) {
    const v = DAY_WORDS[dm[1]];
    if (typeof v === "string") wd = +v;
    else add = v;
    q = q.replace(DAY_RE, " ");
  }
  const place = q.replace(FILLER_RE, " ").replace(/[,!?;]/g, " ").replace(/\s+/g, " ").trim();
  return { ok: true, h, mi, add, wd, place };
}

/** The local date a parsed time refers to, given today's date and ISO weekday there. */
export function targetDate(parsed, todayDate, todayWd) {
  if (parsed.wd) return addDays(todayDate, (parsed.wd - todayWd + 7) % 7);
  return addDays(todayDate, parsed.add || 0);
}
