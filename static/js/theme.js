// Light or dark theme. The page follows the system setting until the visitor picks one with
// the header toggle (in the menu on phones); the choice is kept in this browser's local storage (theme.v1) and set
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

  // Two switches: in the header, and in the menu sheet on phones. Both stay in step.
  function sync() {
    for (const b of document.querySelectorAll("[data-theme-set]")) {
      b.setAttribute("aria-pressed", String(b.dataset.themeSet === current()));
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const groups = document.querySelectorAll("#theme-toggle, #menu .theme-sw");
    if (!groups.length) return;
    // Without JavaScript a switch could do nothing, so each starts hidden.
    for (const g of groups) g.hidden = false;
    sync();
    document.addEventListener("click", (e) => {
      const b = e.target.closest("[data-theme-set]");
      if (!b) return;
      root.dataset.theme = b.dataset.themeSet;
      try {
        localStorage.setItem(KEY, b.dataset.themeSet);
      } catch {
        // storage blocked: the choice lasts for this page only
      }
      sync();
    });
    media.addEventListener("change", sync);
  });
})();
