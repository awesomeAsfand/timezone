// Live clocks on server-rendered pages and in the widget (data-short, data-fmt="24").
// Cached pages never contain the current time; each clock is drawn here from the page's
// own offset data (the server's tzdata), switching to the new offset at the next clock
// change if the page stays open that long.
const pad = (n) => String(n).padStart(2, "0");
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
  "September", "October", "November", "December"];

function draw(el, now) {
  const changeAt = Number(el.dataset.changeAt) || Infinity;
  const offset = Number(now >= changeAt ? el.dataset.offsetAfter : el.dataset.offset);
  const t = new Date(now + offset * 60000);
  const h = t.getUTCHours();
  const mi = pad(t.getUTCMinutes());
  const day = DAYS[t.getUTCDay()];
  if ("short" in el.dataset) {
    // The widget: "3:05 pm Fri" or "15:05 Fri".
    const clock = el.dataset.fmt === "24" ? `${pad(h)}:${mi}` : `${h % 12 || 12}:${mi} ${h < 12 ? "am" : "pm"}`;
    el.textContent = `${clock} ${day.slice(0, 3)}`;
    return;
  }
  el.textContent = `${h % 12 || 12}:${mi}:${pad(t.getUTCSeconds())} ${h < 12 ? "am" : "pm"}, `
    + `${day} ${t.getUTCDate()} ${MONTHS[t.getUTCMonth()]}`;
}

const clocks = document.querySelectorAll("[data-clock]");
function tick() {
  const now = Date.now();
  clocks.forEach((el) => draw(el, now));
}
if (clocks.length) {
  tick();
  setInterval(tick, 1000);
}
