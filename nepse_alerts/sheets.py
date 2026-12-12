"""Google Sheets I/O (gspread). All writes use RAW so Sheets never reinterprets
numbers or dates (the old system's date-in-currency-column bug)."""
import json
import os

import gspread
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
LIVE, ALERTS, PRICES = "Live Positions", "Alerts", "Prices"
SETTINGS, STATUS, SYSTEM = "Settings", "Status", "System Alerts"
REMIND_LABEL = "Remind about pending alerts daily (YES/NO)"
PRICE_HEADERS = ["Symbol", "Last Trade Date", "Open", "High", "Low", "Close",
                 "Prev Close", "Volume", "Traded Latest Session"]


class SheetSetupError(RuntimeError):
    pass


def connect():
    info = json.loads(os.environ["GOOGLE_CREDENTIALS"])
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    return gspread.authorize(creds).open_by_key(os.environ["SHEET_ID"])


def worksheet(book, title):
    try:
        return book.worksheet(title)
    except gspread.WorksheetNotFound:
        raise SheetSetupError(
            f'Tab "{title}" not found. In the Sheet run: Trading System > Set up / repair sheets.')


def read_table(ws):
    """Return (headers, rows) where each row is a dict plus '_row' (1-based sheet row)."""
    values = ws.get_all_values()
    if not values:
        return [], []
    headers = [h.strip() for h in values[0]]
    rows = []
    for i, raw in enumerate(values[1:], start=2):
        if not any(str(c).strip() for c in raw):
            continue
        rec = {h: (raw[j] if j < len(raw) else "") for j, h in enumerate(headers) if h}
        rec["_row"] = i
        rows.append(rec)
    return headers, rows


def require_headers(headers, needed, tab):
    missing = [h for h in needed if h not in headers]
    if missing:
        raise SheetSetupError(f'Tab "{tab}" is missing columns {missing}. Run Trading System > Set up / repair sheets.')


def read_setting(book, label, default=""):
    ws = worksheet(book, SETTINGS)
    for row in ws.get_all_values():
        if row and row[0].strip() == label:
            return (row[1] if len(row) > 1 else "").strip() or default
    return default


def append_dict_rows(ws, headers, rows):
    if not rows:
        return
    ws.append_rows([[r.get(h, "") for h in headers] for r in rows], value_input_option="RAW")


def apply_updates(ws, headers, updates):
    """updates: [(sheet_row, {header: value})] -> one batched RAW write."""
    data = []
    for row, changes in updates:
        for header, value in changes.items():
            if header in headers:
                a1 = gspread.utils.rowcol_to_a1(row, headers.index(header) + 1)
                data.append({"range": a1, "values": [[value]]})
    if data:
        ws.batch_update(data, raw=True)


def write_prices(ws, table, latest_session):
    rows = [PRICE_HEADERS]
    for symbol in sorted(table):
        r = table[symbol]
        rows.append([
            symbol, r["date"], r["open"], r["high"], r["low"], r["close"],
            "" if r["prev_close"] is None else r["prev_close"], r["volume"],
            "YES" if r["date"] == latest_session else "NO",
        ])
    ws.clear()
    ws.update(rows, "A1", raw=True)


def write_status(ws, fields):
    """fields: ordered list of (label, value). Rows 1-8 keep the old layout so the
    existing Status formatting / staleness rule keep working."""
    ws.update([[k, v] for k, v in fields], "A1", raw=True)
