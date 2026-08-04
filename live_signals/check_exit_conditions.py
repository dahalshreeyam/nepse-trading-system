"""
Checks every OPEN position in Trade Journal against the two exit
conditions (8% intraday stop, 30-week SMA trend exit using the prior
week's held-static value), using the latest available daily data. Any
trigger gets written to Exit Alerts - you then manually use "Log Exit
for Selected Row" in Trade Journal to record the actual close-out.

Never touches existing Exit Alerts rows or their Acknowledged state -
only adds a new alert if there isn't already an unacknowledged one for
that same symbol+reason, to avoid re-alerting every single day for a
condition you haven't acted on yet.
"""

import os
import json
from pathlib import Path
from datetime import datetime, timedelta
import pandas as pd
import gspread
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
JOURNAL_TAB = "Trade Journal"
ALERTS_TAB = "Exit Alerts"
ADJUSTED_DIR = Path("data/adjusted/stocks")
WEEKLY_INDICATORS_FILE = Path("data/weekly/stocks_indicators.csv")
STOP_PCT = 0.92

ALERTS_HEADER = ["Symbol", "Entry Price", "Current Close", "MA30",
                 "Hard Stop Level", "Reason", "Acknowledged"]


def week_start(d):
    ts = pd.Timestamp(d)
    return ts - pd.Timedelta(days=(ts.weekday() + 1) % 7)


def get_latest_daily(symbol, max_lookback=15):
    files = sorted(ADJUSTED_DIR.glob("*.csv"), reverse=True)
    for f in files[:max_lookback]:
        df = pd.read_csv(f)
        row = df[df["Symbol"] == symbol]
        if not row.empty:
            date = datetime.strptime(f.stem, "%Y-%m-%d").date()
            return date, row["Low"].values[0], row["Close"].values[0]
    return None, None, None


def get_prior_week_sma30(symbol, as_of_date, sma_lookup):
    this_week = week_start(as_of_date).date()
    prior_week = this_week - timedelta(days=7)
    return sma_lookup.get((symbol, pd.Timestamp(prior_week)), None)


def run():
    creds_json = os.environ["GOOGLE_CREDENTIALS"]
    sheet_id = os.environ["SHEET_ID"]

    creds_dict = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    client = gspread.authorize(creds)
    sheet = client.open_by_key(sheet_id)

    journal_ws = sheet.worksheet(JOURNAL_TAB)
    alerts_ws = sheet.worksheet(ALERTS_TAB)

    journal_values = journal_ws.get_all_values()
    if len(journal_values) < 2:
        print("Trade Journal has no positions - nothing to check.")
        return
    j_header = journal_values[0]
    symbol_idx = j_header.index("Symbol")
    entry_price_idx = j_header.index("Entry Price")
    status_idx = j_header.index("Status")

    open_positions = []
    for row in journal_values[1:]:
        if len(row) > status_idx and row[status_idx].strip().upper() == "OPEN":
            if row[symbol_idx].strip() and row[entry_price_idx].strip():
                open_positions.append((row[symbol_idx].strip(), float(row[entry_price_idx].strip())))

    print(f"Checking {len(open_positions)} open position(s): {[p[0] for p in open_positions]}")

    if not WEEKLY_INDICATORS_FILE.exists():
        print(f"{WEEKLY_INDICATORS_FILE} not found - the weekly workflow "
              f"hasn't produced/committed it yet. Skipping exit-condition "
              f"check for today rather than crashing; this will start "
              f"working once 'Update MRS Crossover Watchlist' has run at "
              f"least once.")
        return

    weekly = pd.read_csv(WEEKLY_INDICATORS_FILE, parse_dates=["week_start"])
    sma_lookup = weekly.set_index(["Symbol", "week_start"])["sma30"]

    alerts_values = alerts_ws.get_all_values()
    a_header = alerts_values[0] if alerts_values else ALERTS_HEADER
    a_symbol_idx = a_header.index("Symbol")
    a_reason_idx = a_header.index("Reason")
    a_ack_idx = a_header.index("Acknowledged")

    existing_unacked = set()
    for row in alerts_values[1:]:
        if len(row) > a_ack_idx and row[a_symbol_idx].strip():
            acked = row[a_ack_idx].strip().upper() == "TRUE"
            if not acked:
                existing_unacked.add((row[a_symbol_idx].strip(), row[a_reason_idx].strip()))

    new_alerts = []
    for symbol, entry_price in open_positions:
        as_of, low, close = get_latest_daily(symbol)
        if as_of is None:
            print(f"  {symbol}: no recent data found, skipping")
            continue

        stop_price = entry_price * STOP_PCT
        sma30 = get_prior_week_sma30(symbol, as_of, sma_lookup)

        reason = None
        if low is not None and low <= stop_price:
            reason = "Stop Loss"
        elif sma30 is not None and close < sma30:
            reason = "SMA Trend Exit"

        if reason is None:
            print(f"  {symbol}: no exit condition triggered (close={close}, stop={stop_price:.2f}, sma30={sma30})")
            continue

        if (symbol, reason) in existing_unacked:
            print(f"  {symbol}: {reason} already alerted and unacknowledged - not duplicating")
            continue

        print(f"  {symbol}: EXIT TRIGGERED - {reason}")
        new_alerts.append([symbol, entry_price, close, sma30 if sma30 is not None else "",
                            round(stop_price, 2), reason, False])

    if not new_alerts:
        print("\nNo new alerts to add.")
        return

    for alert_row in reversed(new_alerts):  # keep latest-first, same convention as Signals
        alerts_ws.insert_row(alert_row, index=2, value_input_option="USER_ENTERED")

    print(f"\nWrote {len(new_alerts)} new alert(s) to '{ALERTS_TAB}'.")


if __name__ == "__main__":
    run()
