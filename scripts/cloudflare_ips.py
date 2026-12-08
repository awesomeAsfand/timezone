"""Refresh the list of Cloudflare IP ranges in two places:

  --caddy            deploy/cloudflare-ips.caddy (whose X-Real-IP Caddy trusts); commit
                     the change and it goes out with the next deploy.
  --firewall ID      the DigitalOcean Cloud Firewall: ports 80 and 443 accept only these
                     ranges. Needs DIGITALOCEAN_TOKEN (a token with firewall read and
                     update). Other rules (SSH) are left as they are.

Cloudflare changes the list rarely; check every few months, or when Cloudflare announces
a change. Run it locally, in the web container:

  docker compose run --rm --no-deps -e DIGITALOCEAN_TOKEN web \
      python scripts/cloudflare_ips.py --caddy --firewall <firewall-id>
"""

import argparse
import datetime
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

# Cloudflare's public API for its ranges (the same list as cloudflare.com/ips; that page
# refuses scripts).
RANGES_API = "https://api.cloudflare.com/client/v4/ips"
USER_AGENT = "worldtimetally-ops/1.0"
CADDY_FILE = Path(__file__).resolve().parent.parent / "deploy" / "cloudflare-ips.caddy"
API = "https://api.digitalocean.com/v2/firewalls/"
WEB_PORTS = {"80", "443"}


def cloudflare_ranges() -> list[str]:
    request = urllib.request.Request(RANGES_API, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=20) as response:
        result = json.loads(response.read())["result"]
    ranges = result["ipv4_cidrs"] + result["ipv6_cidrs"]
    if len(ranges) < 10:
        sys.exit(f"Only {len(ranges)} ranges came back from Cloudflare; not changing anything.")
    return ranges


def write_caddy(ranges: list[str]) -> None:
    day = datetime.date.today()
    today = f"{day.day} {day:%B %Y}"
    CADDY_FILE.write_text(
        f"# Cloudflare's IP ranges (https://www.cloudflare.com/ips/), checked {today}.\n"
        "# Caddy trusts CF-Connecting-IP only from these. "
        "Refresh: scripts/cloudflare_ips.py --caddy\n"
        f"trusted_proxies static {' '.join(ranges)}\n"
    )
    print(f"Wrote {len(ranges)} ranges to {CADDY_FILE}")


def call(method: str, url: str, token: str, body=None) -> dict:
    request = urllib.request.Request(
        url,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        reason = exc.read().decode(errors="replace")
        sys.exit(f"DigitalOcean refused {method} {url}: {exc.code} {reason}")


def update_firewall(firewall_id: str, ranges: list[str]) -> None:
    """Replace the port 80 and 443 rules, using only the add-rules and remove-rules calls
    (a token with firewall read and update is enough; the deploy job uses the same)."""
    token = os.environ.get("DIGITALOCEAN_TOKEN")
    if not token:
        sys.exit("Set DIGITALOCEAN_TOKEN.")
    url = API + firewall_id
    firewall = call("GET", url, token)["firewall"]
    old = [r for r in firewall["inbound_rules"] if r["ports"] in WEB_PORTS]
    new = [
        {"protocol": "tcp", "ports": port, "sources": {"addresses": ranges}}
        for port in sorted(WEB_PORTS)
    ]
    if old:
        call("DELETE", url + "/rules", token, {"inbound_rules": old})
    call("POST", url + "/rules", token, {"inbound_rules": new})
    print(f"Firewall {firewall['name']}: ports 80 and 443 now accept {len(ranges)} ranges")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--caddy", action="store_true")
    parser.add_argument("--firewall", metavar="ID")
    args = parser.parse_args()
    if not args.caddy and not args.firewall:
        parser.error("say --caddy, --firewall ID, or both")
    ranges = cloudflare_ranges()
    if args.caddy:
        write_caddy(ranges)
    if args.firewall:
        update_firewall(args.firewall, ranges)


if __name__ == "__main__":
    main()
