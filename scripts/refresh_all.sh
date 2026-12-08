#!/bin/bash
# Monthly refresh: dispensing data (Services Australia), PBS schedule (API CSV zip) and AEMP price lists.
# Each download step skips files already present, so running it more often is harmless.
set -e
cd "$(dirname "$0")/.."
PY="${PY:-$HOME/.venvs/pbs-calculator/bin/python}"   # CI sets PY=python
LOG=data/processed/refresh.log
mkdir -p data/processed
{
  echo "=== refresh $(date '+%Y-%m-%d %H:%M') ==="
  $PY scripts/download_sa.py
  $PY scripts/build_data.py
  $PY scripts/download_schedule.py
  $PY scripts/build_schedule.py
  $PY scripts/download_prices.py
  $PY scripts/build_prices.py
  echo "=== done ==="
} 2>&1 | tee -a "$LOG"
