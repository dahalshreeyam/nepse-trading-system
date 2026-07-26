import csv
import os
import re
import sys
import time
from datetime import date, timedelta

from playwright.sync_api import sync_playwright

BASE_URL = "https://nepsealpha.com/nepse-data"
OUTPUT_DIR = "data/nepse_daily_by_symbol"


def get_page_and_token(playwright):
    browser = playwright.chromium.launch(headless=True)
    context = browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
    page = context.new_page()
    page.goto(BASE_URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(8000)  # give Cloudflare's challenge time to resolve

    html = page.content()
    print(f"DEBUG: page length = {len(html)}")
    print(f"DEBUG: contains 'smx_passport'? {'smx_passport' in html}")

    patterns = [
        r'smx_passport&quot;:&quot;(.*?)&quot;',
        r'smx_passport\\":\\"(.*?)\\"',
        r'"smx_passport":"(.*?)"',
    ]
    token = None
    for pattern in patterns:
        match = re.search(pattern, html)
        if match:
            token = match.group(1)
            break

    if not token:
        os.makedirs("debug", exist_ok=True)
        page.screenshot(path="debug/failure.png", full_page=True)
        with open("debug/failure.html", "w") as f:
            f.write(html)
        raise RuntimeError("Could not find token in page — see debug/failure.png and debug/failure.html")

    return browser, context, page, token


def fetch_day(context, token, day_str):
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
    response = context.request.post(
        BASE_URL,
        data=payload,
        headers={"X-Requested-With": "XMLHttpRequest"},
        timeout=30000,
    )
    if response.status != 200:
        return None
    try:
        data = response.json()
    except Exception:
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

    with sync_playwright() as playwright:
        browser, context, page, token = get_page_and_token(playwright)
        request_count = 0

        for day in daterange(start, end):
            day_str = day.strftime("%Y-%m-%d")

            # Refresh the browser session every 100 requests
            if request_count > 0 and request_count % 100 == 0:
                browser.close()
                browser, context, page, token = get_page_and_token(playwright)

            rows = fetch_day(context, token, day_str)
            request_count += 1

            if not rows:
                time.sleep(0.5)
                continue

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

        browser.close()


if __name__ == "__main__":
    main()
