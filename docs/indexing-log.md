# Indexing log

One row per wave released in production. Release the next wave (`release_wave`) only when
at least 70% of published pages show as indexed in Google Search Console's Pages report,
checked about two weeks after the last release (see "Staged release to Google" in
`BRIEF.md`). Waves released on a development machine are not logged.

| Wave | Released | Pages published | Indexed after 2 weeks | Indexed after 4 weeks | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | not yet (launch) | 148 planned | | | `data/wave1.csv`; `/widget/` waits for Phase 5 |

## AI answer engines

Weekly, from GA4 referrals and Caddy's logs (from launch).

| Week of | Referrals: chatgpt.com | perplexity.ai | claude.ai | gemini.google.com | copilot.microsoft.com | AI crawler requests | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
