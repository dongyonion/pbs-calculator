# PBS Item Calculator

A web calculator for Australian **Pharmaceutical Benefits Scheme (PBS)** dispensing.
Enter PBS item codes, a molecule or brand, or a condition (e.g. *non small cell lung cancer*). For any month range it shows:
- scripts dispensed, government benefit and estimated dosage units;
- the result nationally or by state, PBS / RPBS;
- a subtotal per item and a grand total.

It also shows AEMP and DPMQ, maximum quantity, repeats, F1/F2, s100 program and Special Pricing Arrangement flags, with a link to each item's PBS restrictions.

**Live site:** see the repository's *About* panel (GitHub Pages).

## Data (all public, © Commonwealth of Australia, CC BY)
| What | Source | Refresh |
|---|---|---|
| Scripts and benefit by item, month, state, scheme (Jan 2015 →) | Services Australia, *Medicare Statistics – PBS Item Data*, [data.gov.au](https://data.gov.au/data/dataset/medicare-statistics) | monthly |
| AEMP, DPMQ/DPMA, strength, form, pack size, max quantity/amount, repeats | PBS [ex-manufacturer price lists](https://www.pbs.gov.au/industry/pricing/ex-manufacturer-price) (EFC and non-EFC) | monthly |
| Restrictions, indications, formulary, notes (SPA) | PBS schedule *API CSV files* ZIP, [PBS publications](https://www.pbs.gov.au/browse/publications) | monthly |

Figures are by month of processing. Government benefit is the published benefit and does not reflect confidential special pricing arrangements. Estimated volume = scripts × maximum quantity per script, so it is an upper bound.

## How it updates
`.github/workflows/refresh-and-deploy.yml` runs on the 3rd and 20th of each month (and on demand from the *Actions* tab). It downloads any new source files, rebuilds the data (`scripts/refresh_all.sh`) and redeploys the site. Each run adds a line to `REFRESH_HISTORY.md`. If a run fails, the previous version of the site stays live.

## Run locally
```
python -m venv ~/.venvs/pbs-calculator && ~/.venvs/pbs-calculator/bin/pip install -r requirements.txt
bash scripts/refresh_all.sh
cd app && python3 -m http.server 8765
```
Then open http://127.0.0.1:8765. Design notes and checks are in `BUILD_LOG.md`.
