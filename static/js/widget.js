// The /widget/ page: pick cities, format and theme; the preview and the embed code follow.
import { searchCities } from "./planner/api.js";

const root = document.getElementById("widget");
const $ = (id) => document.getElementById(id);
const max = Number(root.dataset.max) || 6;
const list = $("w-list");
const esc = (s) => String(s).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);

let found = [];

function slugs() {
  return [...list.querySelectorAll("li[data-slug]")].map((li) => li.dataset.slug);
}

function choice(name) {
  return document.querySelector(`input[name="${name}"]:checked`).value;
}

function update() {
  const s = slugs();
  const query = `c=${s.join(",")}&fmt=${choice("fmt")}&theme=${choice("theme")}`;
  const height = 56 + 44 * s.length;
  const frame = $("w-preview");
  frame.hidden = !s.length;
  if (s.length) {
    frame.src = `/embed/clock/?${query}`;
    frame.height = height;
  }
  $("w-code").value = s.length
    ? `<iframe src="${location.origin}/embed/clock/?${query}" title="World clock" width="320" height="${height}" style="border:0" loading="lazy"></iframe>`
    : "";
  $("w-copy").disabled = !s.length;
  $("w-addf").querySelector("input").disabled = s.length >= max;
  $("w-msg").textContent = s.length >= max ? `The widget shows at most ${max} cities.` : "";
}

function itemHtml(c) {
  const label = `${c.name}, ${c.country}`;
  return `<li class="flex items-center justify-between gap-3 rounded-lg border border-slate-300 px-3 dark:border-slate-700" data-slug="${esc(c.slug)}"><span>${esc(label)}</span><button type="button" class="h-11 px-2 underline" data-remove="${esc(c.slug)}">Remove<span class="sr-only"> ${esc(c.name)}</span></button></li>`;
}

list.addEventListener("click", (e) => {
  const b = e.target.closest("[data-remove]");
  if (!b) return;
  b.closest("li").remove();
  update();
  $("w-q").focus();
});

$("w-addf").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("w-q").value.trim();
  if (!q) return;
  $("w-msg").textContent = "Searching…";
  try {
    // Zone abbreviations and UTC rows are not cities the widget can show.
    found = (await searchCities(q, 6)).filter((c) => c.id && !c.via && !slugs().includes(c.slug));
  } catch {
    $("w-msg").textContent = "Search failed. Try again.";
    return;
  }
  $("w-results").innerHTML = found.map((c, i) => `<li><button type="button" class="min-h-11 text-left underline" data-add="${i}">Add ${esc(c.name)}, ${esc([c.region, c.country].filter(Boolean).join(", "))}</button></li>`).join("");
  $("w-msg").textContent = found.length ? `${found.length} ${found.length > 1 ? "matches" : "match"}.` : "No city matches.";
});

$("w-results").addEventListener("click", (e) => {
  const b = e.target.closest("[data-add]");
  if (!b || slugs().length >= max) return;
  const c = found[+b.dataset.add];
  list.insertAdjacentHTML("beforeend", itemHtml(c));
  $("w-results").innerHTML = "";
  $("w-q").value = "";
  update();
  $("w-msg").textContent = `${c.name} added.`;
  $("w-q").focus();
});

for (const input of document.querySelectorAll('input[name="fmt"], input[name="theme"]')) {
  input.addEventListener("change", update);
}

$("w-copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText($("w-code").value);
    $("w-copied").textContent = "Code copied.";
  } catch {
    $("w-code").select();
    $("w-copied").textContent = "Your browser blocked copying: the code is selected, press Ctrl+C or ⌘C.";
  }
  if (typeof window.siteTrack === "function") window.siteTrack("widget_code_copied", { cities: slugs().length });
});

// The page works without JavaScript (fixed cities); these controls need it.
for (const el of document.querySelectorAll("[data-remove], #w-addf, #w-copy")) el.hidden = false;
update();
