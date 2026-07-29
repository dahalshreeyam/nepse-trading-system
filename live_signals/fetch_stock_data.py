"""
Step 2 of the daily pipeline: pull today's stock-price CSV from the
already-running OmitNomis/ShareSansarScraper repo.

We do NOT scrape sharesansar.com ourselves for stock data — that repo already
does it daily and commits a clean CSV. We just fetch that file.

Design notes (per the locked production spec):
- Runs ~6:00 PM NPT, 1 hour after ShareSansar's own ~5:00 PM run.
- If today's file is missing, retry once after a delay, then flag clearly
  rather than silently reusing yesterday's data.
- Nepal Standard Time is UTC+5:45 — must compute "today" in NPT, not in
  whatever timezone the runner defaults to (this is exactly the kind of
  off-by-one-day bug we just saw evidence of in the source repo's history).
"""

import requests
from datetime import datetime, timedelta, timezone
import io
import pandas as pd

NPT = timezone(timedelta(hours=5, minutes=45))
RAW_BASE = "https://raw.githubusercontent.com/OmitNomis/ShareSansarScraper/master/docs/Data"


def npt_today() -> datetime.date:
    """
    Effective 'trading day' in Nepal Standard Time, regardless of runner's
    local TZ.

    If it's currently before noon NPT, this is treated as still checking
    the PREVIOUS calendar day. Our scheduled runs only ever target 6:00 PM
    and 10:45 PM NPT - GitHub Actions' scheduler has been confirmed to
    delay runs by several hours (sometimes 5+), which can push a run past
    midnight NPT. Without this adjustment, a heavily-delayed "final
    attempt" run would compute "today" as the actual next calendar day,
    check for data that can't possibly exist yet (that day's session
    hasn't happened), and fire a false failure alert - even though the
    prior day's data was already fetched successfully. A noon cutoff
    gives generous buffer for any realistic delay while still being safe:
    any run landing between midnight and noon is essentially certain to
    be a delayed evening check, never a legitimate new day's check.
    """
    now = datetime.now(NPT)
    if now.hour < 12:
        return (now - timedelta(days=1)).date()
    return now.date()


def fetch_stock_csv(target_date=None, timeout=15):
    """
    Fetch the stock CSV for target_date (defaults to today in NPT).
    Returns (dataframe, status) where status is one of:
      'ok'        - file found and parsed
      'not_found' - file doesn't exist yet for that date (market may be
                    closed, or the upstream scraper hasn't run/committed yet)
      'error'     - unexpected fetch/parse failure
    """
    if target_date is None:
        target_date = npt_today()

    filename = target_date.strftime("%Y_%m_%d") + ".csv"
    url = f"{RAW_BASE}/{filename}"

    try:
        resp = requests.get(url, timeout=timeout)
    except requests.RequestException as e:
        return None, f"error: request failed ({e})"

    if resp.status_code == 404:
        return None, "not_found"
    if resp.status_code != 200:
        return None, f"error: unexpected status {resp.status_code}"

    try:
        df = pd.read_csv(io.StringIO(resp.text))
    except Exception as e:
        return None, f"error: parse failed ({e})"

    return df, "ok"


if __name__ == "__main__":
    # Test run: today in NPT, plus a fallback check of a known-good recent
    # date so we can see both the 'ok' and (if today isn't posted yet) the
    # 'not_found' path.
    today = npt_today()
    print(f"NPT date computed as: {today}")

    df, status = fetch_stock_csv(today)
    print(f"Fetch for {today}: status={status}")
    if status == "ok":
        print(f"  rows={len(df)}, columns={list(df.columns)}")
        print(df.head(3))
    else:
        print("  (expected if today's file isn't posted yet at this hour)")

    # Sanity-check against a date we know exists from the earlier clone
    known_good = datetime(2026, 7, 23).date()
    df2, status2 = fetch_stock_csv(known_good)
    print(f"\nFetch for known-good date {known_good}: status={status2}")
    if status2 == "ok":
        print(f"  rows={len(df2)}, columns={list(df2.columns)}")
