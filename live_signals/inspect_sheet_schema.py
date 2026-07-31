"""
One-off inspection: reads the ACTUAL header row (and a couple of sample
data rows, if any) from the existing Signals and Trade Journal tabs, so
we build the real sync/tracking logic against the true schema rather
than guessing at it.
"""

import os
import json
import gspread
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
TABS_TO_INSPECT = ["Signals", "Trade Journal", "Exit Alerts"]


def run():
    creds_json = os.environ["GOOGLE_CREDENTIALS"]
    sheet_id = os.environ["SHEET_ID"]

    creds_dict = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    client = gspread.authorize(creds)
    sheet = client.open_by_key(sheet_id)

    for tab_name in TABS_TO_INSPECT:
        print(f"\n{'='*60}")
        print(f"TAB: {tab_name}")
        print('='*60)
        try:
            ws = sheet.worksheet(tab_name)
        except gspread.WorksheetNotFound:
            print("  (tab not found)")
            continue

        all_values = ws.get_all_values()
        print(f"Total rows (incl header): {len(all_values)}")
        if len(all_values) == 0:
            print("  (completely empty)")
            continue

        print(f"Header row: {all_values[0]}")
        for i, row in enumerate(all_values[1:6], start=1):
            print(f"  Sample row {i}: {row}")

        # also check for any checkboxes / data validation on the header
        # row's columns (gspread's get_all_values only gives text values,
        # not formatting/validation - flagging this limitation)
        print("\n  (Note: this only shows cell VALUES, not checkbox/data-"
              "validation formatting - if there's a checkbox column, it'll "
              "show as TRUE/FALSE text here, which still tells us which "
              "column it's in.)")


if __name__ == "__main__":
    run()
