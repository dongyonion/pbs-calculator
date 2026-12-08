"""Download Services Australia 'PBS Item Data' CSVs from data.gov.au (Medicare Statistics dataset).

Picks every half-year file ("Jan to Jun YYYY", "Jul to Dec YYYY") plus single-month files for
months that no half-year file covers yet. Files already on disk are skipped, so re-running
monthly only fetches what is new.

Usage:  python scripts/download_sa.py
"""
import json, re, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "services_australia"
CKAN = "https://data.gov.au/data/api/3/action/package_show?id=c8cee0b0-7b3a-4555-9bbb-f2acc0e4182b"
UA = {"User-Agent": "Mozilla/5.0 (PBS-calculator data refresh)"}
MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def months_covered(name):
    n = name.lower()
    m = re.match(r"\s*(jan to jun|jul to dec)\s+(\d{4})", n)
    if m:
        y = int(m.group(2))
        rng = range(1, 7) if m.group(1) == "jan to jun" else range(7, 13)
        return {(y, k) for k in rng}, "half"
    m = re.match(r"\s*(" + "|".join(MONTHS) + r")\s+(\d{4})", n)
    if m:
        return {(int(m.group(2)), MONTHS.index(m.group(1)) + 1)}, "month"
    return None, None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    res = json.loads(get(CKAN))["result"]["resources"]
    items = [r for r in res if re.search(r"pbs item data", r["name"], re.I)]
    halves, singles = [], []
    for r in items:
        cov, kind = months_covered(r["name"])
        if not cov:
            print("skip (unrecognised name):", r["name"]); continue
        (halves if kind == "half" else singles).append((r, cov))
    covered = set().union(*[c for _, c in halves]) if halves else set()
    chosen = [r for r, _ in halves] + [r for r, c in singles if not c <= covered]
    print(f"{len(items)} PBS Item Data resources; downloading {len(chosen)} "
          f"({len(halves)} half-year + {len(chosen) - len(halves)} monthly)")
    for r in chosen:
        fn = OUT / Path(r["url"]).name
        if fn.exists() and fn.stat().st_size > 0:
            print("have", fn.name); continue
        t = time.time()
        data = get(r["url"])
        fn.write_bytes(data)
        print(f"got  {fn.name}  {len(data)/1e6:.1f} MB  {time.time()-t:.0f}s", flush=True)
    (OUT / "_manifest.json").write_text(json.dumps(
        [{"name": r["name"], "url": r["url"], "file": Path(r["url"]).name,
          "last_modified": r.get("last_modified") or r.get("created")} for r in chosen], indent=1))


if __name__ == "__main__":
    sys.exit(main())
