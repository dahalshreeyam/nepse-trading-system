"""
fetch_daily.py
Pulls the latest trading day's data for all NEPSE stocks + the NEPSE Index.
Run once daily, after market close (~5:30 PM Nepal time), via GitHub Actions.

Stock data: ShareSansar's public JSON archive (well-documented, no auth needed).
Index data: basic-bgnr/NepseUnofficialApi, installed and run directly within this
workflow (not a hosted third-party server) - it talks straight to nepalstock.com,
the exchange's own site, handling NEPSE's token-based auth internally.

NOTE: an earlier version of this script used a hosted convenience API
(nepseapi.surajrimal.dev). That project's own terms explicitly prohibit use in
"any production trading system," and its hosted server carries no uptime
guarantee (free-tier cloud instance, can vanish without notice). Switched away
from it for both reasons - not just the 403 error it was returning.

Outputs:
  raw/latest_stocks.json  - raw API response for stocks (kept for audit trail)
  raw/latest_index.json   - raw NEPSE index snapshot
"""
import requests
import json
import os
from datetime import datetime

RAW_DIR = "raw"
os.makedirs(RAW_DIR, exist_ok=True)

STOCK_API_URL = "https://omitnomis.github.io/ShareSansarScraper/api/latest.json"


def fetch_stocks():
    resp = requests.get(STOCK_API_URL, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    with open(os.path.join(RAW_DIR, "latest_stocks.json"), "w") as f:
        json.dump(data, f)
    print(f"Fetched stock data: {data.get('date')}, {data.get('count')} rows")
    return data


def fetch_index():
    """
    Uses the nepse-unofficial-api library (installed via requirements.txt from
    basic-bgnr's GitHub repo) to pull the NEPSE Index directly from nepalstock.com.

    NOTE: the exact method name/return shape below is based on documentation
    review, not a live-tested call (no internet access was available while
    writing this script). If this errors on the first real run, check the
    library's README for the correct method name and adjust accordingly -
    this is expected to need one round of live debugging.
    """
    try:
        from nepse import Nepse  # provided by the basic-bgnr package
        nepse = Nepse()
        nepse.setTLSVerification(False)  # nepalstock.com has known SSL cert issues
        index_data = nepse.getNepseIndex()
        with open(os.path.join(RAW_DIR, "latest_index.json"), "w") as f:
            json.dump(index_data, f, default=str)
        print(f"Fetched index data: {index_data}")
        return index_data
    except Exception as e:
        print(f"WARNING: index fetch failed ({e}). Index-dependent signals will be skipped today.")
        with open(os.path.join(RAW_DIR, "latest_index_FAILED.json"), "w") as f:
            json.dump({"error": str(e), "attempted_at": datetime.now().isoformat()}, f)
        return None


if __name__ == "__main__":
    stocks = fetch_stocks()
    index = fetch_index()
    print("Daily fetch complete.")
