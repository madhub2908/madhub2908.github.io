# NSW Development Applications pipeline

Feeds the dashboard at [madhubhaskar.info/da-dashboard.html](https://madhubhaskar.info/da-dashboard.html).

**Source:** NSW Planning Portal, Online DA Data API (no key required; Creative Commons Attribution).
`GET https://api.apps1.nsw.gov.au/eplanning/data/v0/OnlineDA`, with paging (`PageSize`, `PageNumber`)
and a required `filters` JSON object passed as HTTP headers.

| Step | File | What it does |
|---|---|---|
| Fetch | `fetch.py` | Pulls DAs lodged in the last 24 months, one calendar month at a time, with retries and polite pacing. Keeps only the fields the dashboard needs. |
| Build | `build.py` | Monthly trends, council comparison, development types, suburbs with the most proposed homes, and data quality checks. Writes `data/da/summary.json` and a tidy `data/da/council_month.csv` for Tableau or Excel. |
| Schedule | `.github/workflows/da-refresh.yml` | Runs every morning at 6am Sydney time on GitHub Actions and commits the refreshed data. |

**Design choices**

- **Decision time is measured by decision month**, not lodgement month. Otherwise recent months look artificially fast, because only the quick decisions have been made yet.
- **Data quality is part of the product.** Every refresh checks for missing or $0 costs, implausible costs ($1bn+, excluded from totals), decisions dated before lodgement, missing locations and more, and the results are shown on the dashboard rather than hidden.
- **Only aggregates are committed.** Raw records stay in the job, so the repository doesn't grow with every refresh.

Run locally:

```bash
python pipelines/da/fetch.py --months 24 --out /tmp/da_records.jsonl.gz
python pipelines/da/build.py --records /tmp/da_records.jsonl.gz --out data/da
```
