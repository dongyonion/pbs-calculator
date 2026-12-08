"""Download the monthly "PBS API CSV files" ZIP from the PBS publications page and extract the tables
build_schedule.py needs into data/raw/pbs_schedule/ (replacing the previous month's CSVs).

This is the same data as the PBS Schedule API, published as one file each month, so no API calls are needed.
Skips the download if that month's ZIP is already present.

Usage:  python scripts/download_schedule.py
"""
import re, sys, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZIPDIR = ROOT / "data" / "raw" / "pbs_schedule_zip"
CSVDIR = ROOT / "data" / "raw" / "pbs_schedule"
PAGE = "https://www.pbs.gov.au/browse/publications"
UA = {"User-Agent": "Mozilla/5.0 (PBS calculator data refresh)"}
NEED = {"items", "restrictions", "item-restriction-relationships", "indications", "restriction-prescribing-text-relationships",
        "item-prescribing-text-relationships", "prescribing-texts", "item-pricing-events", "schedules"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
        return r.read()


def main():
    html = get(PAGE).decode("utf-8", "replace")
    links = re.findall(r'href="([^"]*?(\d{4}-\d{2}-\d{2})-PBS-API-CSV-files\.zip[^"]*)"', html, flags=re.I)
    if not links:
        print("No PBS API CSV ZIP link found on", PAGE); return 1
    href, date = max(links, key=lambda x: x[1])
    url = href if href.startswith("http") else "https://www.pbs.gov.au" + href
    ZIPDIR.mkdir(parents=True, exist_ok=True); CSVDIR.mkdir(parents=True, exist_ok=True)
    dest = ZIPDIR / f"{date}-PBS-API-CSV-files.zip"
    if dest.exists() and dest.stat().st_size:
        print(f"  have {dest.name}")
    else:
        data = get(url.replace("&amp;", "&"))
        if not data.startswith(b"PK"):
            print(f"  ! {url} did not return a ZIP"); return 1
        dest.write_bytes(data); print(f"  downloaded {dest.name} ({len(data)/1e6:.1f} MB)")
    z = zipfile.ZipFile(dest)
    for old in CSVDIR.glob("*.csv"):
        old.unlink()
    n = 0
    for info in z.infolist():
        name = Path(info.filename).stem
        if name in NEED and info.filename.endswith(".csv"):
            (CSVDIR / f"{name}.csv").write_bytes(z.read(info)); n += 1
    print(f"Schedule {date}: extracted {n} tables to {CSVDIR}")


if __name__ == "__main__":
    sys.exit(main())
