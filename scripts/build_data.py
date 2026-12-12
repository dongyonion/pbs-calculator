"""Build the calculator's data from Services Australia 'PBS Item Data' CSVs.

Input : data/raw/services_australia/*.csv   (from scripts/download_sa.py)
Output: data/processed/pbs_item_month.parquet  full detail (item x month x state x scheme x patient category)
        app/data/meta.js                       months, states, schemes, categories, item list
        app/data/shards/NNN.js                 per-item monthly series, 256 shards loaded on demand

Notes
- 'Month of Processing' is when Services Australia processed the claim, not the date of supply.
- Benefit = Australian Government benefit paid (published, before any confidential special pricing
  arrangements / rebates). Services = number of PBS/RPBS scripts processed.
- Item codes are normalised by stripping leading zeros and upper-casing ('02622B' -> '2622B').

Usage:  python scripts/build_data.py
"""
import json, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "services_australia"
PROC = ROOT / "data" / "processed"
APPDATA = ROOT / "app" / "data"
NSHARDS = 256
MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]
STATE_ORDER = ["NSW", "VIC", "QLD", "SA", "WA", "TAS", "NT", "ACT"]
COLS = {"year": "year", "month of processing": "month", "item number": "item", "state": "state",
        "scheme": "scheme", "patient category": "category", "services": "services", "benefit": "benefit"}


def shard_of(code):  # must match shardOf() in app/index.html
    h = 0
    for ch in code:
        h = (h * 31 + ord(ch)) % NSHARDS
    return h


def norm_code(c):
    c = str(c).strip().upper()
    return c.lstrip("0") or c


def to_num(s):
    s = s.astype(str).str.strip()
    neg = s.str.startswith("(") | s.str.startswith("-")
    v = pd.to_numeric(s.str.replace(r"[\$,()\-\s]", "", regex=True), errors="coerce").fillna(0)
    return v.where(~neg, -v)


def read_one(path):
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        for skip, line in enumerate(fh):
            if line.lower().startswith('"year"') or line.lower().startswith("year,"):
                break
        else:
            raise ValueError(f"{path.name}: no header row starting with Year")
    df = pd.read_csv(path, skiprows=skip, dtype=str, keep_default_na=False,
                     encoding="utf-8-sig", encoding_errors="replace")
    df.columns = [COLS.get(c.strip().lower(), c.strip().lower()) for c in df.columns]
    missing = set(COLS.values()) - set(df.columns)
    if missing:
        raise ValueError(f"{path.name}: missing columns {missing}")
    df = df[df["year"].str.fullmatch(r"\d{4}")]  # drop footer/total lines
    m = df["month"].str.strip().str.lower().map({k: i + 1 for i, k in enumerate(MONTHS)})
    out = pd.DataFrame({
        "month": pd.to_datetime(dict(year=df["year"].astype(int), month=m, day=1)),
        "item": df["item"].map(norm_code),
        "state": df["state"].str.strip().str.upper(),
        "scheme": df["scheme"].str.strip(),
        "category": df["category"].str.strip(),
        "services": to_num(df["services"]).astype("int64"),
        "benefit": to_num(df["benefit"]).round(2),
    })
    out["source"] = path.name
    return out


def pick_latest_source(df, order):
    """Each month comes from exactly one file: the most recently published file that contains it
    (by data.gov.au last_modified, then file name). Rows for that month in older files are dropped whole,
    so a revised month is never a mix of two releases."""
    rank = {src: (order.get(src, ""), src) for src in df["source"].unique()}
    best = df[["month", "source"]].drop_duplicates()
    best = best.assign(r=best["source"].map(rank)).sort_values("r").groupby("month")["source"].last()
    return df[df["source"] == df["month"].map(best)]


def main():
    t0 = time.time()
    log = []
    say = lambda s: (print(s, flush=True), log.append(s))
    manifest = json.loads((RAW / "_manifest.json").read_text()) if (RAW / "_manifest.json").exists() else []
    order = {m["file"]: (m.get("last_modified") or "") for m in manifest}
    files = sorted(RAW.glob("*.csv"), key=lambda p: (order.get(p.name, ""), p.name))
    if manifest:
        # Only the files download_sa.py currently selects. Monthly files left on disk after a half-year file
        # replaced them (e.g. July-2026 once "Jul to Dec 2026" is out) are ignored.
        stale = [f.name for f in files if f.name not in order]
        if stale:
            say(f"Ignoring {len(stale)} file(s) no longer in the manifest: {', '.join(stale)}")
        files = [f for f in files if f.name in order]
    say(f"Reading {len(files)} files")
    frames = []
    for f in files:
        d = read_one(f)
        frames.append(d)
        say(f"  {f.name}: {len(d):,} rows, {d['month'].min():%Y-%m} to {d['month'].max():%Y-%m}")
    df = pd.concat(frames, ignore_index=True)
    key = ["month", "item", "state", "scheme", "category"]
    before = len(df)
    df = df.groupby(key + ["source"], as_index=False)[["services", "benefit"]].sum()
    df = pick_latest_source(df, order)
    say(f"Combined {before:,} rows -> {len(df):,} (repeated keys within a file summed; "
        f"each month taken whole from the latest file that contains it)")

    # Validation
    months = pd.date_range(df["month"].min(), df["month"].max(), freq="MS")
    gaps = sorted(set(months) - set(df["month"].unique()))
    say(f"Coverage {months[0]:%Y-%m} to {months[-1]:%Y-%m} ({len(months)} months); "
        f"missing months: {', '.join(f'{g:%Y-%m}' for g in gaps) or 'none'}")
    say(f"Distinct item codes: {df['item'].nunique():,}; states: {sorted(df['state'].unique())}; "
        f"schemes: {sorted(df['scheme'].unique())}")
    neg = (df["services"] < 0).sum()
    if neg:
        say(f"Note: {neg:,} rows with negative services (claim reversals) kept as published")

    PROC.mkdir(parents=True, exist_ok=True)
    df.drop(columns="source").to_parquet(PROC / "pbs_item_month.parquet", index=False)

    # App data: aggregate patient categories -> item x month x state x scheme
    states = [s for s in STATE_ORDER if s in set(df["state"])] + sorted(set(df["state"]) - set(STATE_ORDER))
    schemes = sorted(df["scheme"].unique())
    mstr = [f"{m:%Y-%m}" for m in months]
    a = df.groupby(["item", "month", "state", "scheme"], as_index=False)[["services", "benefit"]].sum()
    a["mi"] = a["month"].map({m: i for i, m in enumerate(months)}).astype(int)
    a["si"] = a["state"].map({s: i for i, s in enumerate(states)}).astype(int)
    a["ki"] = a["scheme"].map({s: i for i, s in enumerate(schemes)}).astype(int)
    a["cents"] = (a["benefit"] * 100).round().astype("int64")
    a["shard"] = a["item"].map(shard_of)
    a = a.sort_values(["item", "mi", "si", "ki"])

    sd = APPDATA / "shards"
    sd.mkdir(parents=True, exist_ok=True)
    for old in sd.glob("*.js"):
        old.unlink()
    total_bytes = 0
    for sh, g in a.groupby("shard"):
        obj = {code: [x["mi"].tolist(), x["si"].tolist(), x["ki"].tolist(),
                      x["services"].tolist(), x["cents"].tolist()] for code, x in g.groupby("item")}
        txt = f"PBS_SHARD({sh},{json.dumps(obj, separators=(',', ':'))});"
        (sd / f"{sh:03d}.js").write_text(txt)
        total_bytes += len(txt)

    # Item list for autocomplete: first/last month seen and last-12-month scripts
    last12 = a[a["mi"] >= len(months) - 12].groupby("item")["services"].sum()
    rng = a.groupby("item")["mi"].agg(["min", "max"])
    items = {c: [int(r["min"]), int(r["max"]), int(last12.get(c, 0))] for c, r in rng.iterrows()}
    meta = {"months": mstr, "states": states, "schemes": schemes, "nShards": NSHARDS,
            "items": items, "built": time.strftime("%Y-%m-%d %H:%M"),
            "sources": [{"name": m["name"], "url": m["url"]} for m in manifest]}
    (APPDATA / "meta.js").write_text("window.PBS_META=" + json.dumps(meta, separators=(",", ":")) + ";")
    say(f"Wrote {a['shard'].nunique()} shards ({total_bytes/1e6:.0f} MB total, "
        f"avg {total_bytes/a['shard'].nunique()/1e6:.2f} MB) and meta.js ({len(items):,} items)")
    say(f"Done in {time.time()-t0:.0f}s")
    (PROC / "build_data.log").write_text("\n".join(log) + "\n")


if __name__ == "__main__":
    sys.exit(main())
