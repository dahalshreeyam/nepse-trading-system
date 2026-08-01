"""
Writes the daily pipeline's run status into a "Status" tab, so pipeline
health is visible directly in the Sheet - not just in GitHub Actions logs.

Tracks two separate timestamps deliberately:
- Last Run Attempted: updates every time this runs, regardless of outcome.
- Last Successful Run: only updates when overall == OK.
Distinguishing these matters: if "attempted" is recent but "successful"
is stale, the pipeline is running but failing repeatedly - a different
problem than the pipeline not running at all (both would be stale).

The actual staleness/red-flag detection is NOT computed here - it's a
native Sheets formula (using NOW()) set up once directly in the sheet,
since that keeps recalculating even if this script stops running
entirely, which is the whole point of a heartbeat check.
"""

import os
import json
from pathlib import Path
from datetime import datetime, timezone
import gspread
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
TAB_NAME = "Status"
STATUS_FILE = Path("data/raw/run_status.txt")


def parse_status_file():
    if not STATUS_FILE.exists():
        return {}
    result = {}
    for line in STATUS_FILE.read_text().strip().splitlines():
        if ":" in line:
            key, val = line.split(":", 1)
            result[key.strip()] = val.strip()
    return result


def run():
    creds_json = os.environ["GOOGLE_CREDENTIALS"]
    sheet_id = os.environ["SHEET_ID"]

    creds_dict = json.loads(creds_json)
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    client = gspread.authorize(creds)
    sheet = client.open_by_key(sheet_id)

    status = parse_status_file()
    if not status:
        print(f"No {STATUS_FILE} found - nothing to sync.")
        return

    try:
        ws = sheet.worksheet(TAB_NAME)
    except gspread.WorksheetNotFound:
        ws = sheet.add_worksheet(title=TAB_NAME, rows=20, cols=6)
        print(f"Created new '{TAB_NAME}' tab.")

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    overall = status.get("overall", "")
    is_success = overall.strip().upper() == "OK"

    # read existing "Last Successful Run" value so we only overwrite it
    # when this run actually succeeded - never touch it on a failed run
    existing_values = ws.get_all_values()
    existing_success_time = ""
    for row in existing_values:
        if len(row) >= 2 and row[0] == "Last Successful Run (UTC)":
            existing_success_time = row[1]
            break

    success_time_to_write = now_utc if is_success else existing_success_time

    rows = [
        ["Field", "Value"],
        ["Last Run Attempted (UTC)", now_utc],
        ["Last Successful Run (UTC)", success_time_to_write],
        ["Target Date (NPT)", status.get("target_date_npt", "")],
        ["Attempt", status.get("attempt", "")],
        ["Stock Fetch", status.get("stock_fetch", "")],
        ["Index Fetch", status.get("index_fetch", "")],
        ["Overall Status (last run)", overall],
    ]

    ws.update(rows, "A1")
    print(f"Wrote pipeline status to '{TAB_NAME}': overall={overall}, "
          f"last successful run={success_time_to_write}")


if __name__ == "__main__":
    run()
