// Live clocks on server-rendered pages. Cached pages never contain the current time; each
// clock is drawn here from the page's own offset data (the server's tzdata), switching to
// the new offset at the next clock change if the page stays open that long.
const pad = (n) => String(n).padStart(2, "0");
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
  "September", "October", "November", "December"];

function draw(el, now) {
  const changeAt = Number(el.dataset.changeAt) || Infinity;
  const offset = Number(now >= changeAt ? el.dataset.offsetAfter : el.dataset.offset);
  const t = new Date(now + offset * 60000);
  const h = t.getUTCHours();
  el.textContent = `${h % 12 || 12}:${pad(t.getUTCMinutes())}:${pad(t.getUTCSeconds())} ${h < 12 ? "am" : "pm"}, `
    + `${DAYS[t.getUTCDay()]} ${t.getUTCDate()} ${MONTHS[t.getUTCMonth()]}`;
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
