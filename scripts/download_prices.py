"""Download the PBS ex-manufacturer price lists (AEMP) published monthly on pbs.gov.au.

Two XLSX files a month: Efficient Funding of Chemotherapy (EFC, s100 chemotherapy) and everything else
(non-EFC: General schedule, HSD and other s100 programs). Links are read from the page because the
published file names are not consistent (e.g. "ex-manuacturer", "ex-manufacture").

Downloads the latest month plus the same month one year earlier (for the AEMP 12-month change).
Files already present are skipped. Writes data/raw/pbs_prices/_manifest.json.

Usage:  python scripts/download_prices.py
"""
import json, re, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "pbs_prices"
PAGE = "https://www.pbs.gov.au/industry/pricing/ex-manufacturer-price"
UA = {"User-Agent": "Mozilla/5.0 (PBS calculator data refresh)"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.read()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    html = get(PAGE).decode("utf-8", "replace")
    links = set(re.findall(r'href="([^"]+?\.xlsx)"', html, flags=re.I))
    files = {}
    for href in links:
        m = re.search(r"(efc|non-efc)-(\d{4}-\d{2}-\d{2})\.xlsx$", href, flags=re.I)
        if not m:
            continue
        kind, date = m.group(1).lower(), m.group(2)
        url = href if href.startswith("http") else "https://www.pbs.gov.au" + href
        files.setdefault(date, {})[kind] = url
    dates = sorted(d for d, v in files.items() if {"efc", "non-efc"} <= set(v))
    if not dates:
        print("No price files found on", PAGE); return 1
    latest = dates[-1]
    y, mth, d = latest.split("-")
    year_ago = f"{int(y) - 1}-{mth}-{d}"
    want = [latest] + ([year_ago] if year_ago in files else [])
    manifest = {"page": PAGE, "latest": latest, "compare": year_ago if year_ago in files else None, "files": []}
    for date in want:
        for kind in ("efc", "non-efc"):
            url = files[date][kind]
            dest = OUT / f"aemp_{kind}_{date}.xlsx"
            if dest.exists() and dest.stat().st_size > 0:
                print(f"  have {dest.name}")
            else:
                data = get(url)
                if not data.startswith(b"PK"):
                    print(f"  ! {url} did not return an XLSX file"); return 1
                dest.write_bytes(data)
                print(f"  downloaded {dest.name} ({len(data)/1e6:.1f} MB)")
            manifest["files"].append({"date": date, "kind": kind, "url": url, "file": dest.name})
    (OUT / "_manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"Latest price list: {latest}" + (f"; comparison: {year_ago}" if year_ago in files else ""))


if __name__ == "__main__":
    sys.exit(main())
