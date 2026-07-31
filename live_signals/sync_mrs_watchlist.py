"""
Writes data/signals/mrs_crossover_watchlist.csv into a dedicated
"MRS Crossover" tab on the NEPSE Trading System Google Sheet.

This is a full overwrite each run, not an append - the watchlist is a
freshly recomputed derived view each time (from compute_mrs_watchlist.py),
not an accumulating log, so clearing and rewriting the whole tab keeps it
correctly in sync with the latest computation rather than accumulating
stale/duplicate rows over time.
"""

import os
import json
import pandas as pd
import gspread
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
TAB_NAME = "MRS Crossover"
SOURCE_FILE = "data/signals/mrs_crossover_watchlist.csv"


def run():
    creds_json = os.environ["GOOGLE_CREDENTIALS"]
    sheet_id = os.environ["SHEET_ID"]

    creds_dict = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    client = gspread.authorize(creds)
    sheet = client.open_by_key(sheet_id)

    df = pd.read_csv(SOURCE_FILE)
    df["crossover_week"] = pd.to_datetime(df["crossover_week"]).dt.strftime("%Y-%m-%d")
    print(f"Loaded {len(df)} rows from {SOURCE_FILE}")

    try:
        ws = sheet.worksheet(TAB_NAME)
        print(f"Found existing '{TAB_NAME}' tab, clearing it for a fresh write.")
        ws.clear()
    except gspread.WorksheetNotFound:
        ws = sheet.add_worksheet(title=TAB_NAME, rows=max(len(df) + 10, 100), cols=10)
        print(f"Created new '{TAB_NAME}' tab.")

    values = [list(df.columns)] + df.values.tolist()
    ws.update(values, "A1")

    print(f"Wrote {len(df)} rows (+ header) to '{TAB_NAME}'.")


if __name__ == "__main__":
    run()
