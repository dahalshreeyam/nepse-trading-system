"""
One-off connection test: verifies the GOOGLE_CREDENTIALS + SHEET_ID
secrets still work, by writing a small test value to a dedicated test
tab. This doesn't touch any real data - it's purely to confirm the
service account (nepse-bot@nepse-trading-system.iam.gserviceaccount.com)
still has valid, working access to the target sheet before we build
anything real on top of it.
"""

import os
import json
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def run():
    creds_json = os.environ["GOOGLE_CREDENTIALS"]
    sheet_id = os.environ["SHEET_ID"]

    creds_dict = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    client = gspread.authorize(creds)

    print(f"Authenticated as: {creds_dict.get('client_email')}")

    sheet = client.open_by_key(sheet_id)
    print(f"Opened sheet: '{sheet.title}'")
    print(f"Existing tabs: {[ws.title for ws in sheet.worksheets()]}")

    test_tab_name = "connection_test"
    try:
        ws = sheet.worksheet(test_tab_name)
        print(f"Found existing '{test_tab_name}' tab, reusing it.")
    except gspread.WorksheetNotFound:
        ws = sheet.add_worksheet(title=test_tab_name, rows=10, cols=2)
        print(f"Created new '{test_tab_name}' tab.")

    now = datetime.now(timezone.utc).isoformat()
    ws.update([["last_successful_test_utc", now]], "A1")
    print(f"Wrote test value: {now}")
    print("\nConnection test PASSED.")


if __name__ == "__main__":
    run()
