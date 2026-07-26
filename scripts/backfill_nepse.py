import requests
import csv
import os
import re
import sys
import time
from datetime import date, timedelta

BASE_URL = "https://nepsealpha.com/nepse-data"
OUTPUT_DIR = "data/nepse_daily_by_symbol"

def get_session_and_token():
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    })
    resp = session.get(BASE_URL, timeout=30)

    print(f"DEBUG: status code = {resp.status_code}")
    print(f"DEBUG: response length = {len(resp.text)}")
    print(f"DEBUG: contains 'smx_passport'? {'smx_passport' in resp.text}")
    print(f"DEBUG: first 1000 chars of response:\n{resp.text[:1000]}")

    patterns = [
        r'smx_passport&quot;:&quot;(.*?)&quot;',
        r'smx_passport\\":\\"(.*?)\\"',
        r'"smx_passport":"(.*?)"',
    ]
    match = None
    for pattern in patterns:
        match = re.search(pattern, resp.text)
        if match:
            break
    if not match:
        raise RuntimeError("Could not find token in page — site structure may have changed.")
    token = match.group(1)
    return session, token

def fetch_day(session, token, day_str):
    payload = {
        "symbol": "NEPSE",
        "specific_date": day_str,
        "start_date": day_str,
        "end_date": day_str,
        "filter_type": "specific-date",
        "price_type": "adjusted",
        "time_frame": "daily",
        "_token": token,
    }
    headers = {"X-Requested-With": "XMLHttpRequest"}
    resp = session.post(BASE_URL, data=payload, headers=headers, timeout=30)
    if resp.status_code != 200:
        return None
    try:
        data = resp.json()
    except ValueError:
        return None
    return data.get("data", [])

def daterange(start, end):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)

def main():
    if len(sys.argv) != 2:
        print("Usage: python backfill_nepse.py <YEAR>")
        sys.exit(1)

    year = int(sys.argv[1])
    start = date(year, 1, 1)
    end = date(year, 12, 31)
    today = date.today()
    if end > today:
        end = today

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    session, token = get_session_and_token()
    request_count = 0

    for day in daterange(start, end):
        day_str = day.strftime("%Y-%m-%d")

        # Refresh session every 100 requests in case it expires
        if request_count > 0 and request_count % 100 == 0:
            session, token = get_session_and_token()

        rows = fetch_day(session, token, day_str)
        request_count += 1

        if not rows:
            time.sleep(0.5)
            continue

        # Group rows by symbol, append to that symbol's CSV
        by_symbol = {}
        for row in rows:
            sym = row.get("symbol")
            if not sym:
                continue
            by_symbol.setdefault(sym, []).append(row)

        for sym, sym_rows in by_symbol.items():
            filepath = os.path.join(OUTPUT_DIR, f"{sym}.csv")
            file_exists = os.path.isfile(filepath)
            with open(filepath, "a", newline="") as f:
                writer = csv.writer(f)
                if not file_exists:
                    writer.writerow(["symbol", "date", "open", "high", "low", "close", "percent_change", "volume"])
                for r in sym_rows:
                    writer.writerow([
                        r.get("symbol"),
                        r.get("f_date"),
                        r.get("open"),
                        r.get("high"),
                        r.get("low"),
                        r.get("close"),
                        r.get("percent_change"),
                        r.get("volume", ""),
                    ])

        print(f"{day_str}: {len(rows)} rows across {len(by_symbol)} symbols")
        time.sleep(0.5)

if __name__ == "__main__":
    main()
