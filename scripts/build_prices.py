"""Build app/data/prices.js from the PBS ex-manufacturer price lists (see download_prices.py).

Per PBS item code (normalised, leading zeros stripped):
  mol      molecule (Legal Instrument Drug)
  form     dose form, e.g. "Tablet"            } split from "Legal Instrument Form",
  str      strength, e.g. "300 mg (as sulfate)" } e.g. "Tablet 300 mg (as sulfate)"
  pack     pack quantity (units per pack)
  mq       maximum quantity per script, in units (non-EFC)
  amt/uom  maximum amount per script and its unit, e.g. 2100 mg (EFC chemotherapy)
  rpts     maximum repeats
  aemp     AEMP per pack (min across brands); aempMax if brands differ
  aemp0    AEMP per pack in the comparison list (same month a year earlier), if different
  dpmq     dispensed price for maximum quantity/amount (community pharmacy setting where listed)
  brands, fml (F1/F2/CDL), prog (program code), rp (responsible person), efc (true for chemotherapy)
AEMP in the file is for the "pricing quantity"; per pack = AEMP x pack quantity / pricing quantity.

Usage:  python scripts/build_prices.py
"""
import json, re, sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "pbs_prices"
OUT = ROOT / "app" / "data" / "prices.js"
LOG = ROOT / "data" / "processed" / "build_prices.log"
UNIT_NOUN = [("tablet", "tablets"), ("capsule", "capsules"), ("sachet", "sachets"), ("patch", "patches"),
             ("suppositor", "suppositories"), ("pessar", "pessaries"), ("lozenge", "lozenges"), ("wafer", "wafers")]


def norm_code(c):
    c = str(c).strip().upper()
    return c.lstrip("0") or c


def split_form(s):
    """'Tablet 300 mg (as sulfate)' -> ('Tablet', '300 mg (as sulfate)')."""
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    m = re.match(r"^(.*?)\s+containing\s+(.*)$", s, flags=re.I)
    if m and not re.search(r"\d", m.group(1)):
        return m.group(1), m.group(2)
    m = re.match(r"^(.*?)\s+(\S*\d.*)$", s)
    return (m.group(1), m.group(2)) if m else (s, "")


def unit_noun(form):
    f = form.lower()
    return next((n for k, n in UNIT_NOUN if k in f), "units")


def amount_unit(strength):
    m = re.search(r"\d[\d.,]*\s*(mg|g|micrograms|microgram|units|unit|mL|IU|million units)\b", strength or "", flags=re.I)
    return m.group(1) if m else ""


def read(path):
    df = pd.read_excel(path, dtype=str).fillna("")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def num(x):
    try:
        return float(str(x).replace(",", "").replace("$", ""))
    except ValueError:
        return None


def per_pack(row):
    a, pq, prq = num(row.get("AEMP")), num(row.get("Pack Quantity")), num(row.get("Pricing Quantity"))
    if a is None:
        return None
    return round(a * pq / prq, 2) if pq and prq else a


def build(files):
    """files: list of (kind, path) for one month -> {code: record}"""
    out = {}
    for kind, path in files:
        df = read(path)
        efc = kind == "efc"
        df["_code"] = df["Item Code"].map(norm_code)
        for code, g in df.groupby("_code"):
            r0 = g.iloc[0]
            form, strength = split_form(r0.get("Legal Instrument Form"))
            prices = sorted({p for p in (per_pack(r) for _, r in g.iterrows()) if p is not None})
            disp = g
            if "Dispensing setting" in g:
                cp = g[g["Dispensing setting"].str.contains("Community", case=False)]
                disp = cp if len(cp) else g
            dp = num(disp.iloc[0].get("DPMA" if efc else "DPMQ"))
            rec = {
                "mol": r0.get("Legal Instrument Drug", ""), "form": form, "str": strength,
                "moa": r0.get("Legal Instrument MoA", ""),
                "brands": sorted(set(g["Brand Name"])), "rp": sorted(set(g["Responsible Person"])),
                "fml": r0.get("Formulary", ""), "prog": r0.get("Program", ""),
                "pack": num(r0.get("Pack Quantity")), "rpts": num(r0.get("Number Repeats" if efc else "Maximum Repeats")),
                "aemp": prices[0] if prices else None, "aempMax": prices[-1] if len(prices) > 1 else None,
                "dpmq": dp, "efc": efc,
            }
            if efc:
                rec["amt"] = num(r0.get("Maximum Amount")); rec["vial"] = num(r0.get("Vial Content"))
                rec["uom"] = amount_unit(strength) or "mg"
            else:
                rec["mq"] = num(r0.get("Maximum Quantity")); rec["unit"] = unit_noun(form)
            out[code] = rec
    return out


def main():
    lines = []
    log = lambda s: (print(s), lines.append(s))
    man = json.loads((RAW / "_manifest.json").read_text())
    by_date = {}
    for f in man["files"]:
        by_date.setdefault(f["date"], []).append((f["kind"], RAW / f["file"]))
    latest = build(by_date[man["latest"]])
    log(f"Price list {man['latest']}: {len(latest):,} item codes "
        f"({sum(v['efc'] for v in latest.values()):,} EFC chemotherapy, {sum(not v['efc'] for v in latest.values()):,} other)")
    if man.get("compare") and man["compare"] in by_date:
        old = build(by_date[man["compare"]])
        n = 0
        for code, rec in latest.items():
            o = old.get(code)
            if o and o["aemp"] and rec["aemp"] and abs(o["aemp"] - rec["aemp"]) > 0.005:
                rec["aemp0"] = o["aemp"]; n += 1
        log(f"Compared with {man['compare']}: AEMP changed for {n:,} item codes")
    payload = {"date": man["latest"], "compare": man.get("compare"), "items": latest}
    OUT.write_text("window.PBS_PRICES=" + json.dumps(payload, separators=(",", ":")) + ";")
    log(f"Wrote {OUT} ({OUT.stat().st_size/1e6:.1f} MB)")
    LOG.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main())
