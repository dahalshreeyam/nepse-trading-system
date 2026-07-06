"""
fetch_daily.py
Pulls the latest trading day's data for all NEPSE stocks + the NEPSE Index.
Run once daily, after market close (~5:30 PM Nepal time), via GitHub Actions.

Outputs:
  raw/latest_stocks.json  - raw API response for stocks (kept for audit trail)
  raw/latest_index.json   - raw API response for index
"""
import requests
import json
import os
from datetime import datetime

RAW_DIR = "raw"
os.makedirs(RAW_DIR, exist_ok=True)

STOCK_API_URL = "https://omitnomis.github.io/ShareSansarScraper/api/latest.json"

# NOTE: this endpoint path is a best-effort guess based on documentation review,
# not a live-tested call (no internet access was available while writing this script).
# If this fails on the first real run, check https://nepseapi.surajrimal.dev/ for the
# correct path (likely something like /NepseIndex or /index/NEPSE) and update INDEX_API_URL.
INDEX_API_URL = "https://nepseapi.surajrimal.dev/NepseIndex"


def fetch_stocks():
    resp = requests.get(STOCK_API_URL, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    with open(os.path.join(RAW_DIR, "latest_stocks.json"), "w") as f:
        json.dump(data, f)
    print(f"Fetched stock data: {data.get('date')}, {data.get('count')} rows")
    return data


def fetch_index():
    try:
        resp = requests.get(INDEX_API_URL, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        with open(os.path.join(RAW_DIR, "latest_index.json"), "w") as f:
            json.dump(data, f)
        print(f"Fetched index data: {data}")
        return data
    except Exception as e:
        print(f"WARNING: index fetch failed ({e}). Index-dependent signals will be skipped today.")
        # Write a marker file so downstream steps know to skip MRS calc for today
        with open(os.path.join(RAW_DIR, "latest_index_FAILED.json"), "w") as f:
            json.dump({"error": str(e), "attempted_at": datetime.now().isoformat()}, f)
        return None


if __name__ == "__main__":
    stocks = fetch_stocks()
    index = fetch_index()
    print("Daily fetch complete.")
