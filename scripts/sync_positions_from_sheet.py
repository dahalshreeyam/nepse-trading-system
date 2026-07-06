"""
sync_positions_from_sheet.py
Reads the "Trade Journal" tab from the Google Sheet and writes any row with
Status = "OPEN" into data/open_positions.csv, which screener.py reads to
check exit conditions (30wk SMA breach / 8% hard stop) each day.

Runs BEFORE screener.py in the daily workflow (needs to happen after
sync_to_sheets.py has run at least once, but logically this is a "pull from
Sheet" step - so it runs early in the pipeline, right after data cleaning).
"""
import gspread
from google.oauth2.service_account import Credentials
import pandas as pd
import os
import json

SHEET_ID = os.environ["SHEET_ID"]
OUTPUT_PATH = "data/open_positions.csv"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def get_client():
    creds_json = json.loads(os.environ["GOOGLE_CREDENTIALS"])
    creds = Credentials.from_service_account_info(creds_json, scopes=SCOPES)
    return gspread.authorize(creds)


def main():
    gc = get_client()
    sh = gc.open_by_key(SHEET_ID)

    try:
        ws = sh.worksheet("Trade Journal")
    except gspread.WorksheetNotFound:
        print("No Trade Journal tab yet - nothing to sync.")
        return

    records = ws.get_all_records()
    if not records:
        print("Trade Journal is empty - nothing to sync.")
        return

    df = pd.DataFrame(records)
    open_positions = df[df["Status"].astype(str).str.upper() == "OPEN"]

    if len(open_positions) == 0:
        print("No open positions currently - writing empty file.")
        pd.DataFrame(columns=["symbol", "entry_date", "entry_price"]).to_csv(OUTPUT_PATH, index=False)
        return

    out = pd.DataFrame({
        "symbol": open_positions["Symbol"],
        "entry_date": open_positions["Entry Date"],
        "entry_price": pd.to_numeric(open_positions["Entry Price"], errors="coerce"),
    }).dropna(subset=["entry_price"])

    out.to_csv(OUTPUT_PATH, index=False)
    print(f"Synced {len(out)} open position(s) from Trade Journal: {list(out['symbol'])}")


if __name__ == "__main__":
    main()
