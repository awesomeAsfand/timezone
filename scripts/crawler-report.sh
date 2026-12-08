#!/usr/bin/env bash
# Count search and AI crawler requests in Caddy's access logs (the last 30 days are kept),
# for docs/indexing-log.md. Runs on the Droplet, in /srv/timezone:
#
#   scripts/crawler-report.sh        the last 7 days
#   scripts/crawler-report.sh 30     the last 30 days
#
# Counts every request and the ones answered 200, by crawler. A user agent can be faked;
# these are counts of what the log says, not verified crawler visits.
set -euo pipefail
cd "$(dirname "$0")/.."
days="${1:-7}"
since="$(date -u -d "$days days ago" +%s)"

docker compose -f docker-compose.prod.yml exec -T caddy sh -c \
  'for f in /data/logs/access*; do case "$f" in *.gz) zcat "$f" ;; *) cat "$f" ;; esac; done' |
  awk -v since="$since" '
    BEGIN {
      n = split("Googlebot Bingbot OAI-SearchBot ChatGPT-User GPTBot Claude-SearchBot Claude-User ClaudeBot PerplexityBot Perplexity-User Google-Extended CCBot Applebot DuckDuckBot YandexBot", bots, " ")
    }
    {
      if (match($0, /"ts":[0-9.]+/) && substr($0, RSTART + 5, RLENGTH - 5) + 0 < since) next
      status = ""
      if (match($0, /"status":[0-9]+/)) status = substr($0, RSTART + 9, RLENGTH - 9)
      for (i = 1; i <= n; i++) if (index($0, bots[i])) {
        all[bots[i]]++
        if (status == "200") ok[bots[i]]++
        break
      }
    }
    END {
      printf "Crawler requests, last %s days\n%-18s %8s %8s\n", "'"$days"'", "crawler", "all", "200"
      for (i = 1; i <= n; i++) printf "%-18s %8d %8d\n", bots[i], all[bots[i]], ok[bots[i]]
    }'
