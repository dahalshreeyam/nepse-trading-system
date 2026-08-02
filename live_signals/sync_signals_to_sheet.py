"""
Syncs recent entry signals into the Signals tab - matching your actual
workflow: latest-first, NEVER auto-deletes anything (you manage row
cleanup manually), only adds genuinely new signals.

Column order matches the real existing schema exactly:
    Converted, Symbol, Signal Week, Detected On, Close, MRS, MA30,
    Volume, 10wk Avg Vol, Logged

Design:
- Reads all existing (Symbol, Signal Week) pairs already in the sheet -
  never touches those rows, regardless of Converted/Logged state.
- New signals get INSERTED at row 2 (right after the header), not
  appended at the bottom - since Google Sheets carries over the
  surrounding row's formatting/checkbox validation on insert, this
  should preserve the checkbox columns correctly.
- When inserting multiple new signals in one run, processes them
  OLDEST-of-the-new-batch first, so that after all insertions the very
  latest signal ends up at the true top - repeatedly inserting at
  position 2 reverses order otherwise.
- New rows default Converted=FALSE, Logged=FALSE.
"""

import os
import json
from pathlib import Path
import pandas as pd
import gspread
from google.oauth2.service_account import Credentials
from datetime import timezone, timedelta

NPT = timezone(timedelta(hours=5, minutes=45))

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
TAB_NAME = "Signals"
ENTRY_SIGNALS_FILE = Path("data/signals/entry_signals.csv")
WEEKLY_INDICATORS_FILE = Path("data/weekly/stocks_indicators.csv")
BACKLOG_DAYS = 30

EXPECTED_HEADER = ["Converted", "Symbol", "Signal Week", "Detected On",
                   "Close", "MRS", "MA30", "Volume", "10wk Avg Vol", "Logged"]


def run():
    creds_json = os.environ["GOOGLE_CREDENTIALS"]
    sheet_id = os.environ["SHEET_ID"]

    creds_dict = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    client = gspread.authorize(creds)
    sheet = client.open_by_key(sheet_id)
    ws = sheet.worksheet(TAB_NAME)

    all_values = ws.get_all_values()
    header = all_values[0] if all_values else EXPECTED_HEADER

    symbol_idx = header.index("Symbol")
    week_idx = header.index("Signal Week")

    existing_pairs = set()
    for row in all_values[1:]:
        if len(row) > week_idx and row[symbol_idx] and row[week_idx]:
            existing_pairs.add((row[symbol_idx].strip(), row[week_idx].strip()))

    print(f"Existing Signals rows with data: {len(existing_pairs)}")

    entries = pd.read_csv(ENTRY_SIGNALS_FILE, parse_dates=["breakout_week"])
    weekly = pd.read_csv(WEEKLY_INDICATORS_FILE, parse_dates=["week_start"])
    latest_week = weekly["week_start"].max()
    cutoff = latest_week - pd.Timedelta(days=BACKLOG_DAYS)

    recent = entries[entries["breakout_week"] >= cutoff].copy()

    # pull MA30 (sma30) from the weekly indicators, matched by symbol+week -
    # entry_signals.csv doesn't carry this column directly
    sma_lookup = weekly.set_index(["Symbol", "week_start"])["sma30"]

    today_str = pd.Timestamp.now(tz=NPT).strftime("%Y-%m-%d")
    new_rows = []
    for _, r in recent.iterrows():
        week_str = r["breakout_week"].strftime("%Y-%m-%d")
        pair = (r["Symbol"], week_str)
        if pair in existing_pairs:
            continue

        sma30 = sma_lookup.get((r["Symbol"], r["breakout_week"]), "")

        new_rows.append({
            "sort_key": r["breakout_week"],
            "row": [
                False,                          # Converted
                r["Symbol"],
                week_str,                        # Signal Week
                today_str,                       # Detected On
                r["breakout_week_close"],
                r["mansfield_rs"],
                sma30 if sma30 != "" else "",
                r["volume"],
                r["vol_avg_10wk"],
                False,                            # Logged
            ],
        })

    print(f"New signals to add: {len(new_rows)}")

    if not new_rows:
        print("Nothing new to insert.")
        return

    # oldest-of-the-new-batch first, so repeated inserts-at-row-2 end
    # with the most recent one at the very top
    new_rows.sort(key=lambda x: x["sort_key"])

    for item in new_rows:
        ws.insert_row(item["row"], index=2, value_input_option="USER_ENTERED")

    print(f"Inserted {len(new_rows)} new row(s) at the top of '{TAB_NAME}'.")


if __name__ == "__main__":
    run()
