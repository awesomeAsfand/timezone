# Indexing log

One row per wave released in production. Release the next wave (`release_wave`) only when
at least 70% of published pages show as indexed in Google Search Console's Pages report,
checked about two weeks after the last release (see "Staged release to Google" in
`BRIEF.md`). Waves released on a development machine are not logged.

| Wave | Released | Pages published | Indexed after 2 weeks | Indexed after 4 weeks | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | 9 Dec 2026 | 147 | | | `data/wave1.csv` (148 approved; `/meeting-planner/` became a redirect to `/`). Sitemap submitted to Search Console 9 Dec 2026. Check 2 weeks: about 23 Dec 2026 |

## AI answer engines

Weekly, from GA4 referrals and Caddy's logs (from launch).

| Week of | Referrals: chatgpt.com | perplexity.ai | claude.ai | gemini.google.com | copilot.microsoft.com | AI crawler requests | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
