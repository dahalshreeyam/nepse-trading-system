"""
Adds live-updating columns to the Trade Journal tab: current price, live
P&L %, and days held so far - computed fresh each day for whatever rows
are currently marked OPEN. This is purely additive:

- Never touches the existing columns (Symbol, Entry Date, Entry Price,
  Exit Date, Exit Price, P&L %, Holding Days, Status) - those remain
  exactly as the Apps Script menu manages them.
- Only writes into NEW columns appended after Status.
- Only computes for rows where Status == 'OPEN' - closed rows are left
  alone entirely (their P&L %/Holding Days already reflect the real,
  manually-logged exit, not a live estimate).

This doubles as a working confirmation that data is actually flowing
each day - if these columns stop updating, that's an obvious visual
signal something in the daily pipeline broke, exactly as intended.
"""

import os
import json
from pathlib import Path
from datetime import datetime, date
import pandas as pd
import gspread
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
TAB_NAME = "Trade Journal"
ADJUSTED_DIR = Path("data/adjusted/stocks")

NEW_COLUMNS = ["Current Price", "Live P&L %", "Live P&L (Rs)",
               "Total Invested (Rs)", "Current Value (Rs)",
               "Days Held (live)", "Last Updated"]


def get_latest_close(symbol):
    """Finds the most recent adjusted close for this symbol, scanning
    backward from the latest available daily file."""
    files = sorted(ADJUSTED_DIR.glob("*.csv"), reverse=True)
    for f in files[:15]:  # a couple weeks' worth of lookback is plenty
        df = pd.read_csv(f)
        row = df[df["Symbol"] == symbol]
        if not row.empty:
            return row["Close"].values[0], f.stem
    return None, None


def run():
    creds_json = os.environ["GOOGLE_CREDENTIALS"]
    sheet_id = os.environ["SHEET_ID"]

    creds_dict = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    client = gspread.authorize(creds)
    sheet = client.open_by_key(sheet_id)
    ws = sheet.worksheet(TAB_NAME)

    all_values = ws.get_all_values()
    if len(all_values) < 2:
        print("Trade Journal has no data rows - nothing to update.")
        return

    headers = all_values[0]

    # add the new column headers if they aren't already there, WITHOUT
    # touching any existing header or data
    existing_new_cols = [c for c in NEW_COLUMNS if c in headers]
    missing_cols = [c for c in NEW_COLUMNS if c not in headers]
    if missing_cols:
        start_col = len(headers) + 1
        ws.update([missing_cols], gspread.utils.rowcol_to_a1(1, start_col))
        headers = headers + missing_cols
        print(f"Added new header columns: {missing_cols}")

    symbol_idx = headers.index("Symbol")
    entry_price_idx = headers.index("Entry Price")
    entry_date_idx = headers.index("Entry Date")
    status_idx = headers.index("Status")
    current_price_idx = headers.index("Current Price")
    pnl_idx = headers.index("Live P&L %")
    pnl_rs_idx = headers.index("Live P&L (Rs)")
    invested_idx = headers.index("Total Invested (Rs)")
    value_idx = headers.index("Current Value (Rs)")
    days_idx = headers.index("Days Held (live)")
    updated_idx = headers.index("Last Updated")

    # Quantity is optional - if it hasn't been added to the sheet yet
    # (or a row simply doesn't have one filled in), the Rs-denominated
    # fields are silently skipped for that row rather than erroring,
    # so this script keeps working even before every position has a
    # quantity recorded.
    quantity_idx = headers.index("Quantity") if "Quantity" in headers else None

    today = date.today()
    updates = []  # list of (row_number, col_number, value)
    checked, updated, skipped_no_data = 0, 0, 0

    for i, row in enumerate(all_values[1:], start=2):  # sheet row 2 onward
        if len(row) <= status_idx or row[status_idx].strip().upper() != "OPEN":
            continue
        checked += 1

        symbol = row[symbol_idx].strip()
        entry_price_str = row[entry_price_idx].strip() if len(row) > entry_price_idx else ""
        entry_date_str = row[entry_date_idx].strip() if len(row) > entry_date_idx else ""
        if not symbol or not entry_price_str:
            continue

        entry_price = float(entry_price_str)
        current_price, as_of = get_latest_close(symbol)

        if current_price is None:
            skipped_no_data += 1
            updates.append((i, current_price_idx + 1, "no recent data"))
            continue

        pnl_pct = (current_price / entry_price - 1) * 100

        days_held = ""
        try:
            entry_dt = pd.to_datetime(entry_date_str).date()
            days_held = (today - entry_dt).days
        except Exception:
            pass

        updates.append((i, current_price_idx + 1, current_price))
        updates.append((i, pnl_idx + 1, round(pnl_pct, 2)))
        updates.append((i, days_idx + 1, days_held))
        updates.append((i, updated_idx + 1, datetime.now().strftime("%Y-%m-%d %H:%M")))

        if quantity_idx is not None:
            qty_str = row[quantity_idx].strip() if len(row) > quantity_idx else ""
            if qty_str:
                try:
                    quantity = float(qty_str)
                    total_invested = quantity * entry_price
                    current_value = quantity * current_price
                    live_pnl_rs = current_value - total_invested
                    updates.append((i, invested_idx + 1, round(total_invested, 2)))
                    updates.append((i, value_idx + 1, round(current_value, 2)))
                    updates.append((i, pnl_rs_idx + 1, round(live_pnl_rs, 2)))
                except ValueError:
                    pass  # quantity cell has something non-numeric - skip Rs fields for this row

        updated += 1

    print(f"Checked {checked} OPEN rows, updated {updated}, "
          f"{skipped_no_data} had no recent data available.")

    if updates:
        cell_list = [gspread.Cell(r, c, v) for r, c, v in updates]
        ws.update_cells(cell_list)
        print(f"Wrote {len(cell_list)} cell updates to '{TAB_NAME}'.")
    else:
        print("No updates to write.")


if __name__ == "__main__":
    run()
