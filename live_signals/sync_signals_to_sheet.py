"""
Syncs RECENT entry signals (trailing 30 days from the latest available
data) to the "Signals" tab - not the full historical backtest record,
which would clutter a sheet meant for live, actionable review.

Per the original spec's backlog design: the trailing 30-day window means
a pipeline gap doesn't silently lose a signal - if the pipeline missed a
few days, the next successful run naturally catches up and re-surfaces
anything still within the window, correctly sorted latest-first.
"""

import os
import json
from pathlib import Path
import pandas as pd
import gspread
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
TAB_NAME = "Signals"
ENTRY_SIGNALS_FILE = Path("data/signals/entry_signals.csv")
WEEKLY_INDICATORS_FILE = Path("data/weekly/stocks_indicators.csv")
BACKLOG_DAYS = 30


def run():
    creds_json = os.environ["GOOGLE_CREDENTIALS"]
    sheet_id = os.environ["SHEET_ID"]

    creds_dict = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    client = gspread.authorize(creds)
    sheet = client.open_by_key(sheet_id)

    entries = pd.read_csv(ENTRY_SIGNALS_FILE, parse_dates=["breakout_week", "entry_week"])

    # reference "latest" point = most recent week actually present in our
    # data, not wall-clock time - keeps this robust regardless of exactly
    # when the pipeline last ran
    latest_week = pd.read_csv(WEEKLY_INDICATORS_FILE, parse_dates=["week_start"])["week_start"].max()
    cutoff = latest_week - pd.Timedelta(days=BACKLOG_DAYS)

    recent = entries[entries["breakout_week"] >= cutoff].copy()
    recent = recent.sort_values("breakout_week", ascending=False).reset_index(drop=True)

    for col in ["breakout_week", "entry_week"]:
        recent[col] = recent[col].dt.strftime("%Y-%m-%d")

    print(f"Latest available week: {latest_week.date()}")
    print(f"Backlog cutoff ({BACKLOG_DAYS} days back): {cutoff.date()}")
    print(f"Total historical signals: {len(entries)}, within trailing window: {len(recent)}")

    try:
        ws = sheet.worksheet(TAB_NAME)
        ws.clear()
        print(f"Found existing '{TAB_NAME}' tab, cleared for fresh write.")
    except gspread.WorksheetNotFound:
        ws = sheet.add_worksheet(title=TAB_NAME, rows=max(len(recent) + 10, 100), cols=12)
        print(f"Created new '{TAB_NAME}' tab.")

    if len(recent) == 0:
        ws.update([["No signals within the trailing 30-day window."]], "A1")
        print("No recent signals to write.")
        return

    values = [list(recent.columns)] + recent.values.tolist()
    ws.update(values, "A1")
    print(f"Wrote {len(recent)} rows (+ header) to '{TAB_NAME}'.")


if __name__ == "__main__":
    run()
