"""Draw the social preview images, one per page type, into static/og/ (1200 x 630 PNG).

Run with `make og-images` (Playwright's Chromium in the e2e image). The images carry no site
name, so they need no change when the brand is chosen. Re-run after editing the text below.
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "static" / "og"

IMAGES = {
    "home": ("World clock and meeting planner", "Every city’s time, weekend and next clock change"),
    "planner": ("Meeting planner", "Find the hours when everyone is at work"),
    "city": ("Time in any city", "Offset now, next clock change, sunrise and weekend"),
    "pair": ("Time difference between two cities", "Conversion table and shared working hours"),
    "zone": ("Time zone converter", "What each abbreviation means and every hour converted"),
    "page": ("World clock and meeting planner", "Times from the IANA time zone database"),
}

# The planner's palette: night sky, working-hours gold, accent red.
TEMPLATE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{{margin:0;width:1200px;height:630px}}
body{{background:#1f2160;color:#fff;font-family:"DejaVu Sans",system-ui,sans-serif;
  display:flex;flex-direction:column;justify-content:center;padding:0 90px;box-sizing:border-box}}
.bar{{display:flex;gap:6px;margin-bottom:56px}}
.bar i{{width:34px;height:34px;border-radius:6px;background:#2d3082}}
.bar i.d{{background:#8f92d8}} .bar i.w{{background:#ffc83d}}
h1{{font-size:68px;line-height:1.08;margin:0 0 26px;max-width:1000px}}
p{{font-size:34px;margin:0;color:#cfcdf5;max-width:1000px}}
</style></head><body>
<div class="bar">{bar}</div><h1>{title}</h1><p>{text}</p></body></html>"""

BAR = [
    "n",
    "n",
    "n",
    "n",
    "n",
    "n",
    "d",
    "d",
    "d",
    "w",
    "w",
    "w",
    "w",
    "w",
    "w",
    "w",
    "w",
    "d",
    "d",
    "d",
    "n",
    "n",
    "n",
    "n",
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    bar = "".join(f'<i class="{c}"></i>' for c in BAR)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 630})
        for name, (title, text) in IMAGES.items():
            page.set_content(TEMPLATE.format(bar=bar, title=title, text=text))
            page.screenshot(path=OUT / f"{name}.png")
            print(f"static/og/{name}.png")
        browser.close()


if __name__ == "__main__":
    main()
