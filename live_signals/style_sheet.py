"""
One-off styling pass for the NEPSE Trading System Google Sheet.

Applies:
- Bold white text on a dark header row, frozen (stays visible on scroll)
- Alternating row banding for readability
- Conditional formatting: green text for positive P&L, red for negative
  (applied to Trade Journal's "P&L %" and "Live P&L %" columns)

Run this once (or re-run any time you want to reapply/refresh styling -
it's idempotent, safe to run repeatedly). Doesn't touch any data values,
only formatting.
"""

import os
import json
import gspread
from google.oauth2.service_account import Credentials
from gspread.utils import a1_range_to_grid_range

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

HEADER_BG = {"red": 0.12, "green": 0.16, "blue": 0.25}   # dark slate
HEADER_TEXT_COLOR = {"red": 1, "green": 1, "blue": 1}     # white
BAND_COLOR = {"red": 0.95, "green": 0.96, "blue": 0.98}   # very light gray-blue

POSITIVE_COLOR = {"red": 0.0, "green": 0.45, "blue": 0.0}
NEGATIVE_COLOR = {"red": 0.75, "green": 0.0, "blue": 0.0}


def style_header_and_freeze(ws):
    """Bold white text on dark background for row 1, frozen."""
    ws.format("1:1", {
        "backgroundColor": HEADER_BG,
        "textFormat": {"bold": True, "foregroundColor": HEADER_TEXT_COLOR},
        "horizontalAlignment": "CENTER",
    })
    ws.freeze(rows=1)


def add_row_banding(sheet, ws):
    """Alternating row colors for the data range, skipping the header."""
    requests = [{
        "addBanding": {
            "bandedRange": {
                "range": {
                    "sheetId": ws.id,
                    "startRowIndex": 1,  # skip header
                },
                "rowProperties": {
                    "headerColor": {"red": 1, "green": 1, "blue": 1},
                    "firstBandColor": {"red": 1, "green": 1, "blue": 1},
                    "secondBandColor": BAND_COLOR,
                },
            }
        }
    }]
    try:
        sheet.batch_update({"requests": requests})
    except Exception as e:
        # banding may already exist from a prior run - not fatal
        print(f"  (banding skipped/already present: {type(e).__name__})")


def add_pnl_conditional_formatting(sheet, ws, column_letter):
    """Green text if value > 0, red text if value < 0, for a given column
    (skipping the header row)."""
    col_range = a1_range_to_grid_range(f"{column_letter}2:{column_letter}1000", ws.id)

    requests = [
        {
            "addConditionalFormatRule": {
                "rule": {
                    "ranges": [col_range],
                    "booleanRule": {
                        "condition": {"type": "NUMBER_GREATER", "values": [{"userEnteredValue": "0"}]},
                        "format": {"textFormat": {"foregroundColor": POSITIVE_COLOR, "bold": True}},
                    },
                },
                "index": 0,
            }
        },
        {
            "addConditionalFormatRule": {
                "rule": {
                    "ranges": [col_range],
                    "booleanRule": {
                        "condition": {"type": "NUMBER_LESS", "values": [{"userEnteredValue": "0"}]},
                        "format": {"textFormat": {"foregroundColor": NEGATIVE_COLOR, "bold": True}},
                    },
                },
                "index": 0,
            }
        },
    ]
    sheet.batch_update({"requests": requests})


def run():
    creds_json = os.environ["GOOGLE_CREDENTIALS"]
    sheet_id = os.environ["SHEET_ID"]

    creds_dict = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    client = gspread.authorize(creds)
    sheet = client.open_by_key(sheet_id)

    ws = sheet.worksheet("Trade Journal")
    print("Styling Trade Journal...")
    style_header_and_freeze(ws)
    add_row_banding(sheet, ws)

    headers = ws.row_values(1)
    for col_name in ["P&L %", "Live P&L %"]:
        if col_name in headers:
            col_idx = headers.index(col_name) + 1
            col_letter = gspread.utils.rowcol_to_a1(1, col_idx).rstrip("1")
            print(f"  Adding conditional coloring to '{col_name}' (column {col_letter})...")
            add_pnl_conditional_formatting(sheet, ws, col_letter)

    print("\nDone with Trade Journal. Check it looks right before we style the other tabs.")


if __name__ == "__main__":
    run()
