"""Build app/data/schedule.js from PBS Schedule API v3 CSV exports.

Drop the CSV exports (from the PBS public API / Postman collection, Accept: text/csv) into
data/raw/pbs_schedule/. File names do not matter: each file is recognised by its columns.

Endpoints used (field names per PBS API v3 Data Dictionary v3.9.1):
  /items  (required)                       pbs_code, li_item_id, li_drug_name/drug_name, schedule_form, brand_name,
                                           determined_price (= AEMP), maximum_prescribable_pack,
                                           maximum_quantity_units, number_of_repeats, pack_size,
                                           maximum_amount + unit_of_measure + determined_qty (chemotherapy items),
                                           formulary (F1/F2/CDL), originator_brand_indicator, program_code,
                                           section100_only_indicator, benefit_type_code, manufacturer_code,
                                           first_listed_date, schedule_code
  /restrictions                            res_code, li_html_text, schedule_html_text
  /item-restriction-relationships          pbs_code, res_code, restriction_indicator (Y restriction / N note or caution)
  /indications                             indication_prescribing_txt_id, condition
  /restriction-prescribing-text-relationships  res_code, prescribing_text_id   (links restrictions -> indications)
  /item-prescribing-text-relationships     pbs_code, prescribing_txt_id         (notes/cautions linked to items)
  /prescribing-texts                       prescribing_txt_id, prescribing_type, prescribing_txt
  /item-pricing-events                     li_item_id, event_type_code, percentage_applied (statutory price reductions)
  /schedules  (optional)                   schedule_code, effective_date

Special Pricing Arrangements: the PBS schedule prints the note "Special Pricing Arrangements apply." on items
with a confidential price. That note reaches us through the notes/cautions links above, so an item is flagged
SPA when any linked note contains "special pricing arrangement". Risk-sharing deeds are not published per item.

If /items is exported for more than one schedule_code, the latest is used for item details and the earliest
is used to show how much the AEMP has changed (price disclosure / statutory reductions).

Usage:  python scripts/build_schedule.py [input_dir] [output.js]
"""
import html, json, re, sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "raw" / "pbs_schedule"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "app" / "data" / "schedule.js"
LOG = (OUT.parent / "build_schedule.log") if len(sys.argv) > 2 else ROOT / "data" / "processed" / "build_schedule.log"

SIGNATURES = {  # endpoint -> columns that identify it (checked in this order)
    "items": {"pbs_code", "li_item_id", "determined_price"},
    "pricing_events": {"li_item_id", "event_type_code"},
    "item_restriction": {"pbs_code", "res_code", "restriction_indicator"},
    "restriction_text_rel": {"res_code", "prescribing_text_id"},
    "restrictions": {"res_code", "li_html_text"},
    "indications": {"indication_prescribing_txt_id", "condition"},
    "item_ptext": {"pbs_code", "prescribing_txt_id"},
    "ptexts": {"prescribing_txt_id", "prescribing_type"},
    "schedules": {"schedule_code", "effective_date"},
}
SPA_RE = re.compile(r"special\s+pricing\s+arrangement", re.I)


def norm_code(c):
    c = str(c).strip().upper()
    return c.lstrip("0") or c


def strip_html(s):
    if not isinstance(s, str):
        return ""
    s = re.sub(r"<br\s*/?>|</p>|</li>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)   # a space, so "<b>1</b>Non-small" doesn't become "1Non-small"
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def num(x):
    try:
        return float(str(x).replace(",", "").replace("$", ""))
    except ValueError:
        return None


def load_tables(log):
    tables = {}
    for f in sorted(RAW.glob("*.csv")):
        df = pd.read_csv(f, dtype=str, keep_default_na=False, encoding_errors="replace")
        df.columns = [c.strip().lower() for c in df.columns]
        df = df.replace({"NULL": "", "null": "", "None": ""})
        cols = set(df.columns)
        kind = None
        for k, sig in SIGNATURES.items():
            if not sig <= cols:
                continue
            if k == "item_ptext" and "res_code" in cols:
                continue
            if k == "schedules" and "pbs_code" in cols:
                continue
            kind = k
            break
        if not kind:
            log(f"  ? {f.name}: not recognised (columns: {', '.join(sorted(cols))[:200]})"); continue
        tables[kind] = pd.concat([tables[kind], df]) if kind in tables else df
        log(f"  {f.name} -> {kind} ({len(df):,} rows)")
    return tables


def schedule_order(codes, schedules):
    """Sort schedule codes oldest -> newest (by effective_date when /schedules is present)."""
    if schedules is not None:
        d = schedules.drop_duplicates("schedule_code").set_index("schedule_code")["effective_date"]
        return sorted(codes, key=lambda c: (str(d.get(c, "")), int(c) if str(c).isdigit() else -1))
    return sorted(codes, key=lambda c: int(c) if str(c).isdigit() else -1)


def latest(df, schedules):
    if "schedule_code" not in df.columns or df.empty:
        return df
    return df[df["schedule_code"] == schedule_order(df["schedule_code"].unique(), schedules)[-1]]


def main():
    lines = []
    log = lambda s: (print(s), lines.append(s))
    if not RAW.exists() or not list(RAW.glob("*.csv")):
        log(f"No CSVs in {RAW}. Export the PBS schedule endpoints there first."); return 1
    t = load_tables(log)
    if "items" not in t:
        log("No /items export found - cannot build schedule."); return 1
    sch = t.get("schedules")
    sdate = {}
    if sch is not None:
        sdate = dict(zip(sch["schedule_code"], sch["effective_date"]))
    all_items = t["items"].assign(_code=t["items"]["pbs_code"].map(norm_code))
    order = schedule_order(all_items["schedule_code"].unique(), sch) if "schedule_code" in all_items else [""]
    sched_code = order[-1]
    items = all_items[all_items["schedule_code"] == sched_code] if "schedule_code" in all_items else all_items
    log(f"Using schedule_code {sched_code} ({sdate.get(sched_code, 'date unknown')}): {len(items):,} item-brand rows"
        + (f"; {len(order)} schedules present, earliest {order[0]} used for AEMP change" if len(order) > 1 else ""))

    # AEMP at the earliest exported schedule, for price-change tracking
    first_price = {}
    if len(order) > 1:
        for code, g in all_items.groupby("_code"):
            for sc in order:
                p = [v for v in g.loc[g["schedule_code"] == sc, "determined_price"].map(num) if v is not None]
                if p:
                    first_price[code] = (min(p), sc); break

    # Restrictions + indications (disease states)
    res_text, note_res = {}, {}
    if "restrictions" in t:
        r = latest(t["restrictions"], sch)
        for rc, li, sh in zip(r["res_code"], r["li_html_text"], r.get("schedule_html_text", r["li_html_text"])):
            res_text[rc] = strip_html(li) or strip_html(sh)
    res_cond = {}
    if "indications" in t and "restriction_text_rel" in t:
        ind = latest(t["indications"], sch)
        cond = dict(zip(ind["indication_prescribing_txt_id"], ind["condition"].map(strip_html)))
        rel = latest(t["restriction_text_rel"], sch)
        for rc, pid in zip(rel["res_code"], rel["prescribing_text_id"]):
            if cond.get(pid):
                res_cond.setdefault(rc, set()).add(cond[pid])
    item_res, item_notes = {}, {}
    if "item_restriction" in t:
        ir = latest(t["item_restriction"], sch)
        for code, rc, flag in zip(ir["pbs_code"].map(norm_code), ir["res_code"], ir["restriction_indicator"].str.upper()):
            (item_notes if flag == "N" else item_res).setdefault(code, []).append(rc)

    # Notes linked directly to items (prescribing texts of type note/caution)
    ptext = {}
    if "ptexts" in t:
        p = latest(t["ptexts"], sch)
        txtcol = "prescribing_txt" if "prescribing_txt" in p else ("prscrbg_txt_html" if "prscrbg_txt_html" in p else None)
        if txtcol:
            ptext = {k: strip_html(v) for k, v in zip(p["prescribing_txt_id"], p[txtcol])}
    spa = set()
    if "item_ptext" in t:
        ip = latest(t["item_ptext"], sch)
        for code, pid in zip(ip["pbs_code"].map(norm_code), ip["prescribing_txt_id"]):
            if SPA_RE.search(ptext.get(pid, "")):
                spa.add(code)
    if "restrictions" in t:  # notes reached via item-restriction-relationships (res_code suffix N)
        r = latest(t["restrictions"], sch)
        note_txt = {rc: strip_html(sh) for rc, sh in zip(r["res_code"], r.get("schedule_html_text", r["li_html_text"]))}
        for code, rcs in item_notes.items():
            if any(SPA_RE.search(note_txt.get(rc, "")) for rc in rcs):
                spa.add(code)
    log(f"Special Pricing Arrangement note found on {len(spa):,} item codes"
        + ("" if ("item_ptext" in t and "ptexts" in t) or "item_restriction" in t else
           " (export item-prescribing-text-relationships + prescribing-texts to detect SPAs)"))

    # Statutory price-reduction events (all exported schedules)
    events = {}
    if "pricing_events" in t:
        idmap = dict(zip(all_items["li_item_id"], all_items["_code"]))
        pe = t["pricing_events"]
        for lid, et, pct, sc in zip(pe["li_item_id"], pe["event_type_code"], pe.get("percentage_applied", pd.Series([""] * len(pe))),
                                    pe.get("schedule_code", pd.Series([""] * len(pe)))):
            code = idmap.get(lid)
            if code:
                events.setdefault(code, set()).add((et, pct or "", sdate.get(sc, sc)))

    texts, text_idx = [], {}
    def tid(s):
        if s not in text_idx:
            text_idx[s] = len(texts); texts.append(s)
        return text_idx[s]

    def first_nonblank(g, *cols):
        for c in cols:
            if c in g:
                v = [x for x in g[c] if str(x).strip()]
                if v:
                    return v[0]
        return ""

    out = {}
    for code, g in items.groupby("_code"):
        prices = sorted({p for p in g["determined_price"].map(num) if p is not None})
        rcs = item_res.get(code, [])
        infusible = first_nonblank(g, "determined_qty").upper() == "Y" or first_nonblank(g, "infusible_indicator").upper() == "Y"
        brands = sorted(set(g["brand_name"])) if "brand_name" in g else []
        orig = sorted(set(g.loc[g["originator_brand_indicator"].str.upper() == "Y", "brand_name"])) \
            if {"originator_brand_indicator", "brand_name"} <= set(g.columns) else []
        rec = {
            "drug": first_nonblank(g, "li_drug_name", "drug_name"),
            "form": first_nonblank(g, "schedule_form", "li_form"),
            "brands": brands,
            "orig": orig,
            "mfr": sorted(set(g["manufacturer_code"])) if "manufacturer_code" in g else [],
            "prog": first_nonblank(g, "program_code"),
            "s100": first_nonblank(g, "section100_only_indicator").upper() == "Y",
            "fml": first_nonblank(g, "formulary").upper(),
            "ben": first_nonblank(g, "benefit_type_code"),
            "aemp": prices[0] if prices else None,
            "aempMax": prices[-1] if len(prices) > 1 else None,
            "packs": num(first_nonblank(g, "maximum_prescribable_pack")),
            "units": num(first_nonblank(g, "maximum_quantity_units")),
            "rpts": num(first_nonblank(g, "number_of_repeats")),
            "pack": num(first_nonblank(g, "pack_size")),
            "listed": first_nonblank(g, "first_listed_date"),
            "cond": sorted({c for rc in rcs for c in res_cond.get(rc, ())}),
            "res": [tid(res_text[rc]) for rc in dict.fromkeys(rcs) if res_text.get(rc)],
        }
        if infusible:
            rec["amt"] = num(first_nonblank(g, "maximum_amount"))
            rec["uom"] = first_nonblank(g, "unit_of_measure")
        if code in spa:
            rec["spa"] = True
        if code in first_price and prices and first_price[code][1] != sched_code:
            p0, sc0 = first_price[code]
            if p0 and abs(prices[0] - p0) > 0.005:
                rec["aemp0"] = p0; rec["aemp0At"] = sdate.get(sc0, sc0)
        if code in events:
            rec["events"] = sorted(events[code], key=lambda e: str(e[2]))
        out[code] = rec

    payload = {"schedule": sched_code, "scheduleDate": sdate.get(sched_code, ""), "items": out, "texts": texts}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("window.PBS_SCHEDULE=" + json.dumps(payload, separators=(",", ":")) + ";")
    n_cond = sum(1 for v in out.values() if v["cond"])
    fml = pd.Series([v["fml"] or "none" for v in out.values()]).value_counts().to_dict()
    log(f"Formulary counts: {fml}; s100-only items: {sum(v['s100'] for v in out.values()):,}; "
        f"chemotherapy (max amount) items: {sum('amt' in v for v in out.values()):,}")
    log(f"Wrote {OUT}: {len(out):,} item codes, {n_cond:,} with indications, "
        f"{len(texts):,} restriction texts, {OUT.stat().st_size/1e6:.1f} MB")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    sys.exit(main())
