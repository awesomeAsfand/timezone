// Requests to the site's own API. Each one gives up after a few seconds, so a slow network
// never blocks the planner: callers fall back to the browser's rules or say search failed.

const TIMEOUT_MS = 6000;

// The data version the page was built with (search results, tables, tzdata, release). It
// goes into every request so the browser never reuses a response from before a data change
// or a deploy, while still caching repeats within one version.
const version = document.querySelector('meta[name="data-version"]')?.content || "";
const withVersion = (url) => (version ? `${url}&v=${encodeURIComponent(version)}` : url);

async function getJson(url) {
  url = withVersion(url);
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(url, { signal: ctrl.signal, headers: { Accept: "application/json" } });
    if (!res.ok) throw new Error(`${res.status} from ${url}`);
    return await res.json();
  } finally {
    clearTimeout(timer);
  }
}

/** City search: [{slug, name, region, country, country_code, timezone, weekend, via?}]. */
export async function searchCities(q, limit = 8) {
  const data = await getJson(`/api/cities/?q=${encodeURIComponent(q)}&limit=${limit}`);
  return data.results;
}

/** Cities by slug (in order), and the city that stands for a time zone. */
export async function lookupCities(slugs, tz = "") {
  const qs = new URLSearchParams({ slugs: slugs.join(",") });
  if (tz) qs.set("tz", tz);
  return getJson(`/api/cities/lookup/?${qs}`);
}

const isoDate = (ms) => new Date(ms).toISOString().slice(0, 10);

/** Offsets and clock changes for zones between two instants (rounded out to whole days). */
export async function fetchZones(tzs, fromMs, toMs) {
  const qs = new URLSearchParams({ tz: tzs.join(","), from: isoDate(fromMs), to: isoDate(toMs + 864e5) });
  return getJson(`/api/zones/?${qs}`);
}
