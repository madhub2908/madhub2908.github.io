"""Turn the raw DA records into small aggregate files for the dashboard and for Tableau.

    python pipelines/da/build.py --records /tmp/da_records.jsonl.gz --out data/da

Writes:
    summary.json      everything the web dashboard needs
    council_month.csv one row per council per month (for Tableau or Excel)
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

BENCHMARK_DAYS = 40
COST_OUTLIER = 1e9  # a single DA costed at $1bn+ is almost always a data-entry error (e.g. cents typed as dollars)


def parse_day(value):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def pct(part, whole):
    return round(100 * part / whole, 1) if whole else None


def median(values):
    return round(statistics.median(values)) if values else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", default="/tmp/da_records.jsonl.gz")
    parser.add_argument("--out", default="data/da")
    args = parser.parse_args()

    with gzip.open(args.records, "rt", encoding="utf-8") as handle:
        records = [json.loads(line) for line in handle if line.strip()]

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    today = date.today()

    for r in records:
        r["_lodged"] = parse_day(r.get("lodged"))
        r["_determined"] = parse_day(r.get("determined"))
        r["_days"] = (r["_determined"] - r["_lodged"]).days if r["_lodged"] and r["_determined"] else None
        r["_month"] = r["_lodged"].strftime("%Y-%m") if r["_lodged"] else None
        try:
            r["_cost"] = float(r.get("cost")) if r.get("cost") is not None else None
        except (TypeError, ValueError):
            r["_cost"] = None
        r["_cost_outlier"] = bool(r["_cost"] and r["_cost"] >= COST_OUTLIER)
        r["_cost_clean"] = 0 if (r["_cost_outlier"] or not r["_cost"]) else r["_cost"]
        try:
            r["_dwellings"] = int(r.get("dwellings") or 0)
        except (TypeError, ValueError):
            r["_dwellings"] = 0
        r["_dec_month"] = r["_determined"].strftime("%Y-%m") if r["_determined"] else None

    valid = [r for r in records if r["_month"]]
    months = sorted({r["_month"] for r in valid})
    last12 = set(months[-12:])
    recent = [r for r in valid if r["_month"] in last12]

    # --- Monthly trend ---
    monthly = []
    for m in months:
        rows = [r for r in valid if r["_month"] == m]
        # Processing time is measured by the month a decision was made, so recent months are not biased
        # towards the quick decisions that happen to be finished already.
        days = [r["_days"] for r in valid if r["_dec_month"] == m and r["_days"] is not None and r["_days"] >= 0]
        monthly.append({
            "month": m,
            "lodged": len(rows),
            "new_dwellings": sum(r["_dwellings"] for r in rows),
            "cost_m": round(sum(r["_cost_clean"] for r in rows) / 1e6, 1),
            "decisions": len(days),
            "median_days": median(days),
        })

    # --- Councils (last 12 months) ---
    decided_recent = [r for r in valid if r["_dec_month"] in last12 and r["_days"] is not None and r["_days"] >= 0]
    by_council = defaultdict(list)
    for r in recent:
        by_council[r.get("council") or "Unknown"].append(r)
    dec_by_council = defaultdict(list)
    for r in decided_recent:
        dec_by_council[r.get("council") or "Unknown"].append(r["_days"])
    councils = []
    for name, rows in by_council.items():
        days = dec_by_council.get(name, [])
        councils.append({
            "council": name,
            "lodged": len(rows),
            "new_dwellings": sum(r["_dwellings"] for r in rows),
            "cost_m": round(sum(r["_cost_clean"] for r in rows) / 1e6, 1),
            "decisions": len(days),
            "median_days": median(days),
            "pct_within_benchmark": pct(sum(1 for d in days if d <= BENCHMARK_DAYS), len(days)),
            "open": sum(1 for r in rows if not r["_determined"] and (r.get("status") or "") not in ("Withdrawn", "Rejected", "Cancelled")),
        })
    councils.sort(key=lambda c: c["lodged"], reverse=True)

    # --- Development types and statuses (last 12 months) ---
    types = Counter(t for r in recent for t in (r.get("types") or []))
    statuses = Counter(r.get("status") or "Unknown" for r in recent)

    # --- Suburbs with the most proposed new dwellings (last 12 months) ---
    suburbs = Counter()
    for r in recent:
        if r["_dwellings"] and r.get("suburb"):
            suburbs[(r["suburb"].title(), r.get("council") or "")] += r["_dwellings"]

    # --- Data quality checks on the public feed (whole window) ---
    n = len(records)
    determined_status_words = ("determined", "approved", "refused", "consent", "issued")
    dq = [
        {
            "check": "Cost of development recorded as $0 or missing",
            "count": sum(1 for r in records if not r["_cost"]),
        },
        {
            "check": "Cost of development of $1 billion or more (likely entry error, excluded from totals)",
            "count": sum(1 for r in records if r["_cost_outlier"]),
        },
        {
            "check": "No lodgement date",
            "count": sum(1 for r in records if not r["_lodged"]),
        },
        {
            "check": "Determination date earlier than lodgement date",
            "count": sum(1 for r in records if r["_days"] is not None and r["_days"] < 0),
        },
        {
            "check": "Status suggests a decision, but no determination date",
            "count": sum(
                1 for r in records
                if not r["_determined"] and any(w in (r.get("status") or "").lower() for w in determined_status_words)
            ),
        },
        {
            "check": "No location coordinates",
            "count": sum(1 for r in records if not r.get("x") or not r.get("y")),
        },
        {
            "check": "Council not recorded",
            "count": sum(1 for r in records if not r.get("council")),
        },
    ]
    for item in dq:
        item["pct"] = pct(item["count"], n)

    # --- Headline numbers (last 12 months) ---
    recent_days = [r["_days"] for r in decided_recent]
    headline = {
        "lodged_12m": len(recent),
        "new_dwellings_12m": sum(r["_dwellings"] for r in recent),
        "cost_bn_12m": round(sum(r["_cost_clean"] for r in recent) / 1e9, 2),
        "decisions_12m": len(recent_days),
        "median_days_12m": median(recent_days),
        "pct_within_benchmark_12m": pct(sum(1 for d in recent_days if d <= BENCHMARK_DAYS), len(recent_days)),
        "open_12m": sum(1 for r in recent if not r["_determined"] and (r.get("status") or "") not in ("Withdrawn", "Rejected", "Cancelled")),
    }

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "as_of": today.isoformat(),
        "window": {"from": months[0] if months else None, "to": months[-1] if months else None},
        "records": n,
        "benchmark_days": BENCHMARK_DAYS,
        "headline": headline,
        "monthly": monthly,
        "councils": councils,
        "types": [{"type": t, "count": c} for t, c in types.most_common(12)],
        "statuses": [{"status": s, "count": c} for s, c in statuses.most_common()],
        "suburbs": [{"suburb": s, "council": c, "new_dwellings": d} for (s, c), d in suburbs.most_common(15)],
        "data_quality": dq,
        "source": "NSW Planning Portal, Online DA Data API. © State Government of NSW and NSW Department of Planning, Housing and Infrastructure. Licensed under Creative Commons Attribution.",
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")

    # --- Tidy table for Tableau ---
    cm = defaultdict(list)
    for r in valid:
        cm[(r["_month"], r.get("council") or "Unknown")].append(r)
    with open(out / "council_month.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["month", "council", "lodged", "new_dwellings", "cost_of_development_excl_outliers", "decisions", "median_days_to_decision", "decisions_within_40_days"])
        dec = defaultdict(list)
        for r in valid:
            if r["_dec_month"] and r["_days"] is not None and r["_days"] >= 0:
                dec[(r["_dec_month"], r.get("council") or "Unknown")].append(r["_days"])
        for key in sorted(set(cm) | set(dec)):
            month, council = key
            rows = cm.get(key, [])
            days = dec.get(key, [])
            writer.writerow([
                month, council, len(rows), sum(r["_dwellings"] for r in rows),
                round(sum(r["_cost_clean"] for r in rows)), len(days), median(days) if days else "",
                sum(1 for d in days if d <= BENCHMARK_DAYS),
            ])

    print(json.dumps({k: summary[k] for k in ("records", "window", "headline")}, indent=1))
    print("Data quality:", json.dumps(dq, indent=1))
    print("Top statuses:", summary["statuses"][:10])
    print("Largest raw costs:", sorted((r["_cost"] or 0 for r in records), reverse=True)[:5])


if __name__ == "__main__":
    main()
