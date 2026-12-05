// Light or dark theme. The page follows the system setting until the visitor picks one with
// the header toggle; the choice is kept in this browser's local storage (theme.v1) and set
// as data-theme on <html>. Loaded in <head> without defer, so a saved choice applies before
// the page is drawn and never flashes the other theme.
(() => {
  const KEY = "theme.v1";
  const root = document.documentElement;
  const media = matchMedia("(prefers-color-scheme: dark)");
  let saved = null;
  try {
    saved = localStorage.getItem(KEY);
  } catch {
    saved = null; // storage blocked: follow the system
  }
  if (saved === "light" || saved === "dark") root.dataset.theme = saved;

  const current = () => root.dataset.theme || (media.matches ? "dark" : "light");

  function sync(group) {
    for (const b of group.querySelectorAll("[data-theme-set]")) {
      b.setAttribute("aria-pressed", String(b.dataset.themeSet === current()));
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const group = document.getElementById("theme-toggle");
    if (!group) return;
    group.hidden = false; // without JavaScript the toggle could do nothing, so it starts hidden
    sync(group);
    group.addEventListener("click", (e) => {
      const b = e.target.closest("[data-theme-set]");
      if (!b) return;
      root.dataset.theme = b.dataset.themeSet;
      try {
        localStorage.setItem(KEY, b.dataset.themeSet);
      } catch {
        // storage blocked: the choice lasts for this page only
      }
      sync(group);
    });
    media.addEventListener("change", () => sync(group));
  });
})();
