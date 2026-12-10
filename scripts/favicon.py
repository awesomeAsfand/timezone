"""Draw the site icon into static/root/ (served at the site root by WhiteNoise): favicon.svg,
and favicon.ico holding 48 x 48 and 32 x 32 PNG images (Google asks for a multiple of 48 px).

Run with `make favicon` (Playwright's Chromium in the e2e image). The icon is the header logo
(`.mark` in assets/css/site.css): a night-blue rounded square with a lilac and a gold circle.
Re-run after changing the logo.
"""

import struct
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "static" / "root"
SIZES = (48, 32)

# The .mark logo at its own scale (30 px box, 9 px corners, 14 px circles 8 px from the top).
SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 30">
<rect width="30" height="30" rx="9" fill="#1f2160"/>
<circle cx="13" cy="15" r="7" fill="#b3aef0"/>
<circle cx="19" cy="15" r="7" fill="#ffc83d" fill-opacity="0.95"/>
</svg>
"""


def ico(pngs: list[tuple[int, bytes]]) -> bytes:
    """An .ico file holding PNG images (supported by every current browser)."""
    header = struct.pack("<HHH", 0, 1, len(pngs))
    entries, data = b"", b""
    offset = len(header) + 16 * len(pngs)
    for size, png in pngs:
        # width, height (0 means 256), colours, reserved, planes, bits per pixel, bytes, offset
        entries += struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(png), offset + len(data))
        data += png
    return header + entries + data


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "favicon.svg").write_text(SVG, encoding="utf-8")
    pngs = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for size in SIZES:
            page = browser.new_page(viewport={"width": size, "height": size})
            page.set_content(
                f'<html><body style="margin:0;background:transparent">'
                f'<div style="width:{size}px;height:{size}px">'
                f"{SVG.replace('<svg ', f'<svg width="{size}" height="{size}" ')}</div>"
                f"</body></html>"
            )
            pngs.append((size, page.screenshot(omit_background=True)))
            page.close()
        browser.close()
    (OUT / "favicon.ico").write_bytes(ico(pngs))
    sizes = ", ".join(map(str, SIZES))
    print(f"Wrote {OUT / 'favicon.svg'} and {OUT / 'favicon.ico'} ({sizes} px)")


if __name__ == "__main__":
    main()
