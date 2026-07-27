"""
Combined daily data pull: stock prices + NEPSE index.

Runs TWICE a day via two separate GitHub Actions cron schedules, 45 min
apart (~6:00 PM and ~6:45 PM NPT) - this replaces an earlier in-script
sleep-based retry, which held the job open (and billable) for up to ~70
minutes/day. Two short, separate runs cost far fewer Actions minutes for
the same effective behavior.

Each run makes ONE attempt per source, no waiting:
- First run (6:00 PM): if data isn't posted yet, that's normal/expected -
  log it clearly but exit 0 (no alert email - avoids daily false alarms).
- Second run (6:45 PM): if STILL missing, that's the real signal - exit 1,
  which triggers GitHub's failure-email alert (confirmed working already).

Which run this is gets passed in via the FINAL_ATTEMPT environment
variable, set by the workflow based on which cron schedule fired.

Output (assumption - adjust paths if your repo structure differs):
    data/raw/stocks/YYYY-MM-DD.csv   - one file per trading day, filtered
    data/raw/nepse_index.csv         - running append-only index history
    data/raw/run_status.txt          - last run's outcome, for the Sheets
                                        heartbeat step (built later)

Zero/blank close or zero volume rows are dropped from the stock data
before saving, not treated as real zero prices - these are typically
suspended/halted or debt instruments for the day, not a real Rs 0 close.
"""

import os
import sys
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd

from fetch_stock_data import fetch_stock_csv, npt_today
from fetch_index_data import fetch_nepse_index

DATA_DIR = Path("data/raw")
STOCKS_DIR = DATA_DIR / "stocks"
INDEX_FILE = DATA_DIR / "nepse_index.csv"
STATUS_FILE = DATA_DIR / "run_status.txt"

FINAL_ATTEMPT = os.environ.get("FINAL_ATTEMPT", "false").lower() == "true"


def try_once(fetch_fn, label, *args):
    """
    Single attempt. Converts any exception into a clean failure rather
    than crashing the whole script (e.g. site layout changes again).
    Returns (data_or_None, ok: bool, message: str).
    """
    try:
        result = fetch_fn(*args)
    except Exception as e:
        return None, False, f"{label}: FAILED ({type(e).__name__}: {e})"

    if isinstance(result, tuple):  # fetch_stock_csv returns (df, status_str)
        data, status = result
        if status == "ok":
            return data, True, f"{label}: ok"
        return None, False, f"{label}: not available ({status})"

    if isinstance(result, dict):  # fetch_nepse_index returns a dict directly
        return result, True, f"{label}: ok"

    return None, False, f"{label}: unexpected result"


def filter_stock_data(df):
    """
    Drops rows with zero/blank Close or zero Volume - these represent
    suspended/halted or debt instruments for the day, not real zero prices.
    Returns (clean_df, dropped_symbols: list).
    """
    before = set(df["Symbol"])

    df = df.copy()
    df["Close"] = pd.to_numeric(df["Close"], errors="coerce")
    df["Vol"] = pd.to_numeric(df["Vol"].astype(str).str.replace(",", ""), errors="coerce")

    clean = df[(df["Close"].notna()) & (df["Close"] > 0) & (df["Vol"].notna()) & (df["Vol"] > 0)]

    dropped = sorted(before - set(clean["Symbol"]))
    return clean, dropped


def run():
    STOCKS_DIR.mkdir(parents=True, exist_ok=True)
    today = npt_today()
    attempt_label = "FINAL attempt (6:45 PM run)" if FINAL_ATTEMPT else "first attempt (6:00 PM run)"
    print(f"=== Daily pull for {today} (NPT) - {attempt_label} ===")

    messages = []

    # --- Stock data ---
    stock_df, stock_ok, stock_msg = try_once(fetch_stock_csv, "stocks", today)
    messages.append(stock_msg)

    stock_dropped = []
    if stock_ok:
        stock_df, stock_dropped = filter_stock_data(stock_df)
        out_path = STOCKS_DIR / f"{today}.csv"
        stock_df.to_csv(out_path, index=False)
        print(f"  wrote {len(stock_df)} rows to {out_path} "
              f"({len(stock_dropped)} symbols dropped: zero close/volume)")
        if stock_dropped:
            print(f"  dropped symbols: {stock_dropped}")

    # --- Index data ---
    index_result, index_ok, index_msg = try_once(fetch_nepse_index, "index")
    messages.append(index_msg)

    if index_ok:
        row = index_result
        already_present = False
        if INDEX_FILE.exists():
            existing = pd.read_csv(INDEX_FILE)
            already_present = str(row["date"]) in existing["date"].astype(str).values

        if already_present:
            print(f"  index row for {row['date']} already present in {INDEX_FILE} - skipping duplicate write")
        else:
            write_header = not INDEX_FILE.exists()
            with open(INDEX_FILE, "a") as f:
                if write_header:
                    f.write("date,open,high,low,close,point_change,pct_change\n")
                f.write(f"{row['date']},{row['open']},{row['high']},{row['low']},"
                        f"{row['close']},{row['point_change']},{row['pct_change']}\n")
            print(f"  appended index row for {row['date']} to {INDEX_FILE}")

    # --- Status summary ---
    overall_ok = stock_ok and index_ok
    status_lines = [
        f"run_time_utc: {datetime.now(timezone.utc).isoformat()}",
        f"target_date_npt: {today}",
        f"attempt: {'final' if FINAL_ATTEMPT else 'first'}",
        f"stock_fetch: {'OK' if stock_ok else 'FAILED'}",
        f"index_fetch: {'OK' if index_ok else 'FAILED'}",
        f"overall: {'OK' if overall_ok else ('NEEDS ATTENTION' if FINAL_ATTEMPT else 'pending (will retry at 6:45 PM)')}",
    ]
    STATUS_FILE.write_text("\n".join(status_lines) + "\n")

    print("\n".join(messages))
    print("\n--- STATUS ---")
    print("\n".join(status_lines))

    if not overall_ok:
        if FINAL_ATTEMPT:
            # This is the real, actionable failure signal - non-zero exit
            # marks the GitHub Actions run as failed, which triggers the
            # confirmed-working failure-email alert.
            sys.exit(1)
        else:
            # First attempt missing data is normal (upstream may just not
            # have posted yet) - log clearly, but don't alarm anyone. The
            # 6:45 PM run will catch it for real if it's still missing.
            print("\n(Not treating this as a failure yet - it's the first "
                  "attempt. No alert sent. Will check again at 6:45 PM.)")
            sys.exit(0)


if __name__ == "__main__":
    run()
