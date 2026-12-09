"""Probe the NSW ePlanning Online DA API to learn its request and response shape."""
import json, urllib.request, urllib.error

BASE = "https://api.apps1.nsw.gov.au/eplanning/data/v0/OnlineDA"

def call(headers, label):
    req = urllib.request.Request(BASE, headers={"Accept": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read().decode("utf-8", "replace")
            print(f"\n=== {label}: HTTP {r.status}, {len(body)} bytes")
            print("Response headers:", dict(r.headers))
            try:
                data = json.loads(body)
            except Exception:
                print(body[:1500]); return
            if isinstance(data, dict):
                print("Top-level keys:", list(data.keys()))
                for k, v in data.items():
                    if isinstance(v, list):
                        print(f"List '{k}' length {len(v)}")
                        if v:
                            print("First item:", json.dumps(v[0], indent=1)[:6000])
                    else:
                        print(f"{k}: {str(v)[:200]}")
            elif isinstance(data, list):
                print("List length", len(data))
                if data: print("First item:", json.dumps(data[0], indent=1)[:6000])
    except urllib.error.HTTPError as e:
        print(f"\n=== {label}: HTTP {e.code}\n{e.read().decode('utf-8','replace')[:1500]}")
    except Exception as e:
        print(f"\n=== {label}: ERROR {e!r}")

call({"PageSize": "2", "PageNumber": "1"}, "paging only")
call({"PageSize": "2", "PageNumber": "1", "filters": json.dumps({"filters": {"LodgementDateFrom": "2026-11-01", "LodgementDateTo": "2026-11-30"}})}, "filters A")
call({"PageSize": "2", "PageNumber": "1", "filters": json.dumps({"filters": {"CouncilDisplayName": "Hornsby Shire Council"}})}, "filters B council")
call({"PageSize": "2", "PageNumber": "1", "filters": json.dumps({"filters": {"ApplicationLastUpdatedFrom": "2026-12-01"}})}, "filters C updated")
