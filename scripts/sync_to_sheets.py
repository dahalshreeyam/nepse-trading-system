"""
sync_to_sheets.py
Writes today's signals (from data/signals/latest_signals.csv) and open-position
exit alerts (from data/signals/open_position_exits.csv) into the Google Sheet.

Auth: uses the service account JSON stored in the GOOGLE_CREDENTIALS GitHub
Secret, injected as an environment variable at runtime (see workflow file).

Sheet layout created/maintained here:
  "Signals" tab       - one row per qualifying entry signal, with a checkbox
                         column the user ticks to convert into a trade
  "Exit Alerts" tab   - one row per open position that has hit an exit condition
"""
import gspread
from google.oauth2.service_account import Credentials
import pandas as pd
import os
import json

SHEET_ID = os.environ["SHEET_ID"]
SIGNALS_PATH = "data/signals/latest_signals.csv"
EXITS_PATH = "data/signals/open_position_exits.csv"

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def get_client():
    creds_json = json.loads(os.environ["GOOGLE_CREDENTIALS"])
    creds = Credentials.from_service_account_info(creds_json, scopes=SCOPES)
    return gspread.authorize(creds)


def get_or_create_worksheet(sh, title, headers):
    try:
        ws = sh.worksheet(title)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=title, rows=200, cols=len(headers) + 2)
        ws.append_row(headers)
    return ws


def apply_checkbox_validation(sh, ws, col_index, num_rows=500):
    """Apply real checkbox formatting (not just text 'True'/'False') to a column.
    Idempotent - safe to call every run."""
    sh.batch_update({
        "requests": [{
            "setDataValidation": {
                "range": {
                    "sheetId": ws.id,
                    "startRowIndex": 1,  # skip header row
                    "endRowIndex": num_rows,
                    "startColumnIndex": col_index,
                    "endColumnIndex": col_index + 1,
                },
                "rule": {
                    "condition": {"type": "BOOLEAN"},
                    "strict": True,
                    "showCustomUi": True,
                },
            }
        }]
    })


def sync_signals(sh):
    headers = ["Converted", "Symbol", "Signal Week", "Detected On", "Close", "MRS", "MA30", "Volume", "10wk Avg Vol", "Logged"]
    ws = get_or_create_worksheet(sh, "Signals", headers)
    apply_checkbox_validation(sh, ws, col_index=0)  # "Converted" is column A
    apply_checkbox_validation(sh, ws, col_index=9)  # "Logged" is column J

    if not os.path.exists(SIGNALS_PATH):
        print("No signals file found - skipping signals sync.")
        return

    df = pd.read_csv(SIGNALS_PATH)
    if len(df) == 0:
        print("No new signals to sync.")
        return

    existing = ws.get_all_records()
    existing_keys = {(str(r.get("Symbol")), str(r.get("Signal Week"))) for r in existing}

    new_rows = []
    for _, row in df.iterrows():
        key = (str(row["symbol"]), str(row["week"]))
        if key in existing_keys:
            continue  # already logged, don't duplicate
        new_rows.append([
            False, row["symbol"], row["week"], row["last_date"],
            row["close"], row["mrs"], row["ma30"], row["volume"], row["vol_avg10"], False,
        ])

    if new_rows:
        ws.append_rows(new_rows, value_input_option="USER_ENTERED")
        print(f"Appended {len(new_rows)} new signal(s) to the Signals tab.")
    else:
        print("All signals already present in the Sheet - nothing new to append.")


def sync_exit_alerts(sh):
    headers = ["Symbol", "Entry Price", "Current Close", "MA30", "Hard Stop Level", "Reason", "Acknowledged"]
    ws = get_or_create_worksheet(sh, "Exit Alerts", headers)
    apply_checkbox_validation(sh, ws, col_index=6)  # "Acknowledged" is column G

    if not os.path.exists(EXITS_PATH):
        print("No exit alerts file found - skipping exit alert sync.")
        return

    try:
        df = pd.read_csv(EXITS_PATH)
    except pd.errors.EmptyDataError:
        print("Exit alerts file is empty - nothing to sync.")
        return

    if len(df) == 0:
        print("No exit alerts to sync.")
        return

    existing = ws.get_all_records()
    existing_symbols_open = {str(r.get("Symbol")) for r in existing if str(r.get("Acknowledged", "")).strip().lower() != "true"}

    new_rows = []
    for _, row in df.iterrows():
        if str(row["symbol"]) in existing_symbols_open:
            continue  # already flagged and not yet acknowledged
        new_rows.append([
            row["symbol"], row["entry_price"], row["current_close"],
            row["ma30"], row["hard_stop_level"], row["reason"], False,
        ])

    if new_rows:
        ws.append_rows(new_rows, value_input_option="USER_ENTERED")
        print(f"Appended {len(new_rows)} new exit alert(s).")
    else:
        print("No new exit alerts to append.")


def main():
    gc = get_client()
    sh = gc.open_by_key(SHEET_ID)
    sync_signals(sh)
    sync_exit_alerts(sh)


if __name__ == "__main__":
    main()
