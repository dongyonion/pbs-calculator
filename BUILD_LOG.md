# PBS Item Calculator: build log

## Session 1 (6 Dec 2026)

### What was built
A website (static HTML, no server or database needed) that calculates **scripts dispensed** and
**government benefit** for any set of PBS item codes over a chosen month range. It can break results down by state,
filter by PBS/RPBS, and show a **subtotal per item and a grand total**. It also has a monthly trend chart, CSV export
and shareable links.
Once the PBS schedule export is loaded, it also shows the drug name, brands, **AEMP**, **max quantity (packs and units)**,
**repeats (and fills per prescription)**, F1/F2, SPA flags, estimated volume, restrictions, and search by **generic or brand name** and by **disease state**.

To open it, double-click `app/index.html`. It uses only plain script files, so it should open straight from the folder in Chrome, Edge or Safari. That hasn't been checked in a normal browser yet; it was tested through a local server. If a browser blocks it, run
`cd app && python3 -m http.server 8765` and open http://127.0.0.1:8765.

### Folder layout
```
PBS/
  app/index.html                 the calculator (open this)
  app/data/meta.js               month list, states, schemes, item list (built)
  app/data/shards/000-255.js     per-item monthly data, 256 files, loaded on demand (built, ~95 MB)
  app/data/schedule.js           PBS schedule details (built once you add the export; not present yet)
  data/raw/services_australia/   27 downloaded "PBS Item Data" CSVs + _manifest.json (823 MB)
  data/raw/pbs_schedule/         put your PBS API CSV exports here (empty)
  data/raw/aihw/                 AIHW ATC-level workbook (extracted from your zip; not used, see below)
  data/processed/pbs_item_month.parquet   full detail table for analysts (DuckDB, pandas, Power BI)
  data/processed/build_data.log  output of the last data build
  scripts/download_sa.py         downloads new monthly files (skips files already present)
  scripts/build_data.py          builds the parquet file and app data
  scripts/build_schedule.py      builds app/data/schedule.js from the PBS API exports
```

### Data sources and decisions
| Need | Source | Notes |
|---|---|---|
| Scripts and benefit by item, month, state | Services Australia *Medicare Statistics*, "PBS Item Data" CSVs, data.gov.au dataset `medicare-statistics` | Columns: Year, Month of Processing, Item Number, State, Scheme (PBS/RPBS), Patient Category, Services, Benefit. Coverage **Jan 2015 – Oct 2026**, 142 months, no gaps, 11,073 item codes, 12.8M rows. |
| AEMP, max quantity, repeats, names, F1/F2, SPA, indications | PBS Schedule API v3 (data.pbs.gov.au). **You export this yourself** (your choice) | Field mapping is from the API v3 Data Dictionary v3.9.1: AEMP = `determined_price` ("also known as AEMP"); max quantity = `maximum_prescribable_pack` (packs) and `maximum_quantity_units` (units); repeats = `number_of_repeats`; formulary = `formulary` (F1/F2/CDL); SPA = the schedule note "Special Pricing Arrangements apply"; disease states = `indications.condition` linked through `restriction-prescribing-text-relationships` to `item-restriction-relationships`, plus the full restriction text. (ATC dropped in session 2.) |
| AIHW "PBS monthly data" (your zip) | AIHW HWE-098 | **Not used.** It is at ATC level 2, given as rates per resident (per ERP), with no item codes, so it can't drive an item-level calculator. It could later feed a "therapy-area context" view. The two zips in the folder are byte-identical. |

- Item codes are normalised: spaces trimmed, upper-cased and leading zeros stripped, so `02622B` and `2622B` are treated as the same code.
- Data is by **month of processing**, not date of supply. The page labels this.
- The patient categories (General, Concessional, Safety Net, RPBS) are kept in the parquet file but added together in the app.
- Benefit is the **published** benefit. It excludes confidential special pricing arrangements and rebates. The page footer states this.
- Item `00` = claims without an item code (mostly RPBS). It is kept and labelled.

### Checks done
- **Reconciliation:** NSW, Jan 2026, summed from the item-level file, against Services Australia's separate *Patient Category* summary file:
  General Ordinary 826,105 scripts / $194,267,861.76 (summary: 815,771 + 10,334 scripts; $189,099,846.13 + $5,168,015.63, Normal + Special arrangements);
  Concessional Ordinary 3,405,006; RPBS Ordinary 92,967. **All match exactly.**
- **App vs database:** for 12936W, 14163K and 5457F (Nov 2025 – Oct 2026), scripts and benefit in the page equal the DuckDB query to the dollar. State rows add up to the subtotals, and subtotals add up to the grand total.
- **Search and input:** search by code prefix; pasting `02622B, 1234A 8254K` adds all three; a code with no dispensing records shows a notice; National and By-state views; FY, CY and rolling presets; shareable link reopens the same view.
- **Schedule loader:** tested on small hand-made sample files (not real PBS data; deleted after the test). Files are recognised by their columns, only the newest `schedule_code` is kept, "4,400.00" parses correctly, and the restriction→indication link works. In the page, disease search ("lung cancer") found the item through its indication, and AEMP, max quantity, repeats and the restriction panel all displayed.
- **Not yet tested:** the loader with your **real** PBS API export. The column names follow the official data dictionary, but they haven't been checked against an actual file.

### How to add the PBS schedule (your step)
1. Open the PBS public API Postman collection (link on https://data.pbs.gov.au/api/api-public.html).
2. Call `/schedules` and note the latest `schedule_code`.
3. For each endpoint below, request it with `schedule_code=<latest>` and header `Accept: text/csv`, and save it as a CSV in `data/raw/pbs_schedule/` (any file name):
   - `items` (required): names, AEMP, max quantity/amount, repeats, F1/F2, originator brand, program (s100)
   - `restrictions`, `item-restriction-relationships`, `indications`, `restriction-prescribing-text-relationships`: restrictions and indication search
   - `item-prescribing-text-relationships`, `prescribing-texts`: notes, used to flag **Special Pricing Arrangements**
   - `item-pricing-events`: statutory price-reduction events
   - `schedules`: dates for each schedule code
   - Optional: `items` for an **older** schedule too (e.g. 12 months ago). The page then shows the AEMP change, e.g. "AEMP −20% since 2025-12-01".
   The public API allows 1 request every 20 seconds, shared by all users, so large endpoints may need paging.
4. Run:
   ```
   ~/.venvs/pbs-calculator/bin/python scripts/build_schedule.py
   ```
   Then reload the page. `data/processed/build_schedule.log` lists which file was recognised as which endpoint, and how many items have F1/F2, s100 and SPA flags.

### Monthly refresh (manual)
```
bash scripts/refresh_all.sh   # everything (see Session 3); or step by step:
~/.venvs/pbs-calculator/bin/python scripts/download_sa.py
~/.venvs/pbs-calculator/bin/python scripts/build_data.py
```
(Python environment: `~/.venvs/pbs-calculator`, with pandas, pyarrow, duckdb, openpyxl and pypdf.
It sits outside OneDrive so it doesn't sync thousands of files.)

### Known limitations and next ideas
- AEMP, quantities and repeats come from the **current** schedule only. Historical price changes aren't shown. The API keeps 13 months, which could support a price-history view later.
- The `schedule.js` file will probably be 5–15 MB because of the restriction texts. That's fine locally; trim it if hosting publicly.
- Possible additions: a patient-category split (General vs Concessional), year-on-year growth columns, market share within an indication, saved item baskets, and putting the site online (e.g. Netlify or Azure Static Web Apps; the `app/` folder is self-contained).

## Session 2 (8 Dec 2026)

### Questions checked
- **Chemotherapy / s100 items are in the data.** Real item codes from the PBS website's EFC (private hospital) and HSD lists were checked against the dataset. All of them have monthly records:
  pembrolizumab 12120X, 13739D, 15210M, 15335D, 15523B; nivolumab 11906P, 13246E, 14232C, 14260M, 15224G; atezolizumab 11927R, 12167J;
  carboplatin 7222D; cisplatin 7224F; paclitaxel 7254T; trastuzumab 7265J; trastuzumab deruxtecan 13713R, 14577F; abatacept (HSD) 9621J, 13705H.
  In Nov 2025 – Oct 2026, 1,259 items averaged over $2,000 per script, $9.2B in total, which is typical of s100.
  **Why they didn't come up:** searching by name needs the PBS schedule export. Until that's loaded, only item codes are searchable. The page now says so instead of "No matching items".
- **SPA / risk share:** the PBS API has no SPA field. The schedule prints the note "Special Pricing Arrangements apply." on affected items (checked on pbs.gov.au for 12120X), and the API carries it as an item note.
  Risk-sharing deeds aren't published per item, so they can't be flagged. The SPA flag is the closest public signal.
- **F1/F2:** `items.formulary` (F1, F2, CDL; blank for RPBS/extemporaneous). F2 means statutory price reductions and price disclosure apply.
  Supporting signals: number of brands, `originator_brand_indicator`, `item-pricing-events`, and the AEMP change when an older schedule is also exported.

### Changes
- **ATC removed** (search, display, export). The focus is molecule + PBS code. Search modes are now "Code · drug · brand" and "Indication · disease".
- **Indication search:** matches PBS indications, then restriction text. Abbreviations are recognised (NSCLC, SCLC excludes non-small cell, RCC, HCC, CLL, AML, CML, MM, DLBCL, NHL, mCRPC, TNBC, HER2, RA, PsA, AS, UC, CD, IBD, MS, COPD, T1DM/T2DM, AMD, SMA, CF, PAH, HCV, HBV, HIV, AD, SLE, GVHD).
- **Indication basket** ("Add all as indication basket"): it remembers the indication. Each item is tagged *Only this indication* or *Also N other indications*, and a summary card shows spend on only-this-indication items plus the extra spend on shared items.
  Services Australia data is by item code, so spend on items covering several indications (e.g. pembrolizumab) can't be split. The total is an upper bound, and a banner says so. The indication is kept in the shareable link (`ind=`).
- **Estimated volume column** = scripts × max quantity per script: units (and packs = scripts × max packs), or the max amount in mg etc. for chemotherapy items.
  **Repeats are not multiplied in.** Each repeat dispensing is already its own script in the Services Australia data, so scripts × max qty × repeats would double count. The figure is an upper bound, since some scripts are dispensed below the maximum.
  Subtotals are always shown. The grand total is shown only when all items are the same molecule and unit.
- **Listing tags** on each item: F1/F2/CDL, program (General / s100 EFC / s100 HSD), **SPA**, brand count + originator, AEMP change, price-reduction events.
  A summary card shows "Benefit on SPA items" and its share of the total.
- CSV export: added molecule, originator brand, formulary, program, SPA, AEMP change, indication fit, max amount + unit, estimated volume/packs. Removed ATC.
- `build_schedule.py` rewritten for the above. Multiple schedules are handled: details come from the latest schedule, and the earliest gives the AEMP change.

### Tests
- Made-up sample files in the real column layout (deleted after the test) were run through `build_schedule.py`:
  - SPA was detected through both routes (the item note link, and a restriction note with suffix N).
  - Formulary, originator, chemotherapy max amount and unit, the AEMP change between two schedules, and the pricing event all came through.
  - In the page, "NSCLC" found both pembrolizumab items through their indications. The basket split was $69.4M only-NSCLC (13739D) + $24.1M shared (12120X, also melanoma), matching each item's own total.
  - Estimated volume: 8,857 scripts × 400 mg = 3,542,800 mg.
- With no schedule loaded, a name search now explains why nothing is found, and code search still works.
- **Still not tested:** a real PBS export. In particular, whether the SPA note text arrives through `prescribing-texts` or `restrictions.schedule_html_text` in practice (both are handled).

## Session 3 (8 Dec 2026)

### New data sources (all public monthly downloads, no API calls, no manual export)
| Need | Source | Script |
|---|---|---|
| Latest AEMP, DPMQ/DPMA, molecule, strength, form, pack size, max quantity (units) / max amount (mg), repeats, formulary, program | PBS **ex-manufacturer price lists**: two XLSX files a month, EFC (s100 chemotherapy) and non-EFC (everything else incl. HSD). https://www.pbs.gov.au/industry/pricing/ex-manufacturer-price | `download_prices.py` → `build_prices.py` → `app/data/prices.js` |
| Restrictions, indications, notes (SPA), F1/F2 | PBS **"PBS API CSV files" ZIP**, published monthly on https://www.pbs.gov.au/browse/publications. It holds the same tables as the API, so **you no longer need to export from Postman**. | `download_schedule.py` → `build_schedule.py` → `app/data/schedule.js` |

- The price list file names on pbs.gov.au contain typos (e.g. "ex-manuacturer", "ex-manufacture"), so the scripts read the links from the page instead of building URLs.
- `download_prices.py` fetches the latest month and the same month a year earlier. The page shows the **12-month AEMP change** (1,409 items changed between Dec 2025 and Dec 2026).
- **AEMP basis fix:** the price list gives AEMP per *pricing quantity*. The page converts it to **per pack** (× pack qty ÷ pricing qty). The schedule's `determined_price` is per pricing quantity too, so the earlier "AEMP / pack" was wrong for items where the two differ. Example: oxycodone 2622B is $2.50 per pack of 20, not $1.25. The price list is now the AEMP source; the schedule value is only a fallback.
- Real build (Dec 2026):
  - Price list: 7,044 item codes (374 EFC, 6,670 other).
  - Schedule: 7,203 item codes, 6,013 with indications. 1,454 carry the "Special Pricing Arrangements apply" note. F2 4,086, F1 2,399, CDL 223.
  - Finding: pembrolizumab item codes are indication-specific (12120X melanoma, 13739D triple-negative breast cancer), so indication baskets split cleanly for many oncology drugs.

### Page changes
- **Free-text indication search:** type "non small cell lung cancer". Hyphens, brackets and capitals are ignored. The phrase must start at a word, and "small cell lung cancer" does **not** match "non-small cell…". If the exact phrase is found nowhere, it falls back to all words in any order. Abbreviations still work.
- **Name search works without the schedule:** molecule and brand come from the price list too.
- **"Restrictions on PBS ↗" link** per item, in the results and summary tables. It opens https://www.pbs.gov.au/medicine/item/<code>, which has restrictions, notes and prices. Codes without leading zeros work there.
- **Summary by item table** (above the chart): PBS item code, molecule, strength, form, pack size, total govt spend, total volume (est.), total scripts. It has a total row (volume totalled separately per unit) and its own CSV export.
- **Dosage units:**
  - A KPI card shows "Est. dosage units" split by unit (tablets, capsules, mg…).
  - Volume = scripts × max quantity per script from the price list (`Maximum Quantity`, or `Maximum Amount` for EFC). It's an upper bound; repeats are already separate scripts.
- **Chart metric filter:**
  - Tick any of Scripts, Govt benefit, Est. dosage units, Est. packs and Benefit per script. Each ticked metric gets its own chart, never a second y-axis.
  - Dosage units get one chart per unit, because tablets and mg can't share an axis.
  - A **Per item / Total** switch shows one total line, which is useful for indication baskets with many items.
  - The choices are saved in the link (`m=`, `total=`).
- The AEMP cell shows DPMQ underneath. The hover text says which list the AEMP came from.
- Data files retry automatically if the browser drops a request (seen when loading a 98-item basket).

### Tests (real data)
- **"non small cell lung cancer":**
  - 98 items, 54,418 scripts, $413.9M govt benefit (Nov 2025 – Oct 2026).
  - $412.1M on items listed only for NSCLC; $0.28M on items shared with other indications. 98% of the benefit is on SPA items.
  - 5 newly listed items have no dispensing yet.
- **"small cell lung cancer":** 18 items (atezolizumab etc.), none of them NSCLC.
- **Summary table values:** afatinib 11336P is 20 mg, Tablet, pack 28, $388,260, 3,920 tablets, 140 scripts. Amivantamab 14807H is 350 mg in 7 mL, 749,700 mg.
- **Charts:** three metric charts render. The Total switch and the per-unit dosage charts (tablets, capsules, mg, units) work.

### Monthly refresh (automated)
- `scripts/refresh_all.sh` runs all six steps and appends to `data/processed/refresh.log`. Each download skips files it already has.
- Scheduled task **"PBS calculator: monthly data refresh"** (Claude app → Scheduled) runs on the **3rd and 20th of each month at 9:00**. It runs twice because the PBS files appear around the 1st and Services Australia publishes later in the month. It runs only while the Claude app is open and the Mac is awake; otherwise it runs at the next launch. It reports what changed and adds a line to the refresh history below.

## Refresh history

## Session 4 (8 Dec 2026): GitHub Pages + cloud refresh
- **Live site:** https://dongyonion.github.io/pbs-calculator/ (public repo https://github.com/dongyonion/pbs-calculator).
- **The repo holds code only** (`app/index.html`, `scripts/`, workflow, README, this log). Downloaded and built data are git-ignored; GitHub Actions rebuilds them on every run, so the repo stays small.
- **Workflow** `.github/workflows/refresh-and-deploy.yml`:
  - **When it runs:** on the 3rd and 20th of each month at 23:00 UTC the day before (9–10am Sydney); on demand from the Actions tab; and on pushes that change the page, scripts or workflow.
  - **What it does:** `scripts/refresh_all.sh` with `PY=python`, then deploys `app/` to Pages.
  - **Download cache:** raw downloads are cached between runs, so only new files are fetched. The cache is about 144 MB compressed, and GitHub evicts it after 7 days unused, so a run sometimes re-downloads everything. That's fine, about 1 GB.
  - **Refresh history:** scheduled and manual runs append a line to `REFRESH_HISTORY.md`. This also stops GitHub from disabling the schedule after 60 days without activity.
  - **On failure:** the previous site stays live, and GitHub emails the account owner.
- **Tests:**
  - Run 1 (push, cold start: downloaded everything from data.gov.au and pbs.gov.au) succeeded.
  - Run 2 (manual, same path as the schedule) restored the cache, skipped existing files, deployed, and committed `REFRESH_HISTORY.md`.
  - The live site matches the local build to the dollar (12936W $461,183,726; 14163K $301,192,483; 5457F $224,995,246; 13739D $69,382,844 for Nov 2025 – Oct 2026).
- **Commit identity** is the GitHub no-reply address, so no personal email is published. GitHub CLI is installed at `~/.local/bin/gh` and signed in.
- **Local Mac refresh task paused** ("PBS calculator: monthly data refresh" in the Claude app's Scheduled list). GitHub Actions now does the refresh. To update the local copy, run `bash scripts/refresh_all.sh` by hand, or switch the task back on.
- **URL options** (not changed yet): rename the repo (the old Pages link won't redirect); rename to `dongyonion.github.io` for a root URL; or use a custom domain via Settings → Pages.
