"""Fetch NSW Development Applications from the NSW Planning Portal Online DA API.

Source: NSW Planning Portal, Online DA Data API (Creative Commons Attribution).
  GET https://api.apps1.nsw.gov.au/eplanning/data/v0/OnlineDA
  Paging and filters travel as HTTP headers. A filter is required.

Pulls applications lodged over the last N months, one calendar month at a time,
and writes one compact record per application to a gzipped JSON-lines file.

    python pipelines/da/fetch.py --months 24 --out /tmp/da_records.jsonl.gz
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date

BASE = "https://api.apps1.nsw.gov.au/eplanning/data/v0/OnlineDA"


def month_starts(months: int, today: date) -> list[tuple[date, date]]:
    """(first day, last day) for the last `months` calendar months, including the current one."""
    out = []
    y, m = today.year, today.month
    for _ in range(months):
        start = date(y, m, 1)
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        end = date.fromordinal(date(ny, nm, 1).toordinal() - 1)
        out.append((start, min(end, today)))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return list(reversed(out))


def get_page(start: date, end: date, page: int, page_size: int) -> dict:
    headers = {
        "Accept": "application/json",
        "PageSize": str(page_size),
        "PageNumber": str(page),
        "filters": json.dumps({"filters": {"LodgementDateFrom": start.isoformat(), "LodgementDateTo": end.isoformat()}}),
    }
    for attempt in range(5):
        try:
            req = urllib.request.Request(BASE, headers=headers)
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            wait = 2 ** attempt * 3
            print(f"  retry {attempt + 1} for {start:%Y-%m} page {page} after error: {exc}", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(f"Failed to fetch {start:%Y-%m} page {page}")


def compact(app: dict) -> dict:
    """Keep only the fields the dashboard needs. No owner or applicant details are in the feed."""
    loc = (app.get("Location") or [{}])[0]
    return {
        "id": app.get("PlanningPortalApplicationNumber"),
        "lodged": app.get("LodgementDate"),
        "determined": app.get("DeterminationDate"),
        "status": app.get("ApplicationStatus"),
        "council": (app.get("Council") or {}).get("CouncilName"),
        "types": [t.get("DevelopmentType") for t in (app.get("DevelopmentType") or []) if t.get("DevelopmentType")],
        "cost": app.get("CostOfDevelopment"),
        "dwellings": app.get("NumberOfNewDwellings"),
        "authority": app.get("DeterminationAuthority"),
        "suburb": loc.get("Suburb"),
        "postcode": loc.get("Postcode"),
        "x": loc.get("X"),
        "y": loc.get("Y"),
        "updated": app.get("DateLastUpdated"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", type=int, default=24)
    parser.add_argument("--page-size", type=int, default=1000)
    parser.add_argument("--out", default="/tmp/da_records.jsonl.gz")
    args = parser.parse_args()

    total = 0
    seen: set[str] = set()
    with gzip.open(args.out, "wt", encoding="utf-8") as handle:
        for start, end in month_starts(args.months, date.today()):
            page, pages = 1, 1
            month_count = 0
            while page <= pages:
                data = get_page(start, end, page, args.page_size)
                pages = int(data.get("TotalPages") or 0)
                for app in data.get("Application") or []:
                    rec = compact(app)
                    if not rec["id"] or rec["id"] in seen:
                        continue
                    seen.add(rec["id"])
                    handle.write(json.dumps(rec) + "\n")
                    month_count += 1
                page += 1
                time.sleep(0.3)  # be polite to a public service
            total += month_count
            print(f"{start:%Y-%m}: {month_count} applications")
    print(f"Total: {total} applications written to {args.out}")


if __name__ == "__main__":
    main()
