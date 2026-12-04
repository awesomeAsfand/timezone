// Google Analytics 4 behind a consent banner, using Consent Mode v2 in its basic form:
// nothing is requested from Google until the visitor presses Accept. Loaded only when
// GA4_MEASUREMENT_ID is set. The choice is kept in this browser (localStorage).

const KEY = "consent.v1";
const script = document.currentScript;
const id = script.dataset.ga;
const banner = document.getElementById("consent");

window.dataLayer = window.dataLayer || [];
function gtag() {
  window.dataLayer.push(arguments);
}
gtag("consent", "default", {
  ad_storage: "denied",
  ad_user_data: "denied",
  ad_personalization: "denied",
  analytics_storage: "denied",
});

let loaded = false;
function load() {
  if (loaded) return;
  loaded = true;
  gtag("consent", "update", { analytics_storage: "granted" });
  gtag("js", new Date());
  gtag("config", id);
  const s = document.createElement("script");
  s.async = true;
  s.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(id)}`;
  document.head.appendChild(s);
}

function stored() {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

function remember(value) {
  try {
    localStorage.setItem(KEY, value);
  } catch {
    // Private browsing: the banner will ask again next visit.
  }
}

/** Remove GA4's cookies (_ga, _ga_<id>) after a visitor withdraws consent. */
function clearCookies() {
  const host = location.hostname;
  for (const part of document.cookie.split(";")) {
    const name = part.split("=")[0].trim();
    if (name === "_ga" || name.startsWith("_ga_")) {
      for (const domain of ["", `; domain=${host}`, `; domain=.${host.replace(/^www\./, "")}`]) {
        document.cookie = `${name}=; Max-Age=0; path=/${domain}`;
      }
    }
  }
}

/** Events from the planner and widget. Sent only after the visitor accepts. */
window.siteTrack = (name, params = {}) => {
  if (stored() === "granted") gtag("event", name, params);
};

function show() {
  banner.hidden = false;
}

document.getElementById("consent-accept").addEventListener("click", () => {
  remember("granted");
  banner.hidden = true;
  load();
});
document.getElementById("consent-reject").addEventListener("click", () => {
  const was = stored();
  remember("denied");
  banner.hidden = true;
  if (was === "granted") {
    gtag("consent", "update", { analytics_storage: "denied" });
    clearCookies();
  }
});
for (const el of document.querySelectorAll("#consent-open, [data-consent-open]")) {
  el.addEventListener("click", show);
}

const choice = stored();
if (choice === "granted") load();
else if (choice !== "denied") show();
