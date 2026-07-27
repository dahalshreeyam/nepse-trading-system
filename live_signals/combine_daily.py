"""
Combined daily data pull: stock prices + NEPSE index, with retry-once logic
and clear failure flagging (per the locked production spec).

Run schedule: ~6:00 PM NPT (1hr buffer after ShareSansar's own ~5PM run).

Output (assumption - adjust paths if your repo structure differs):
    data/raw/stocks/YYYY-MM-DD.csv   - one file per trading day, filtered
    data/raw/nepse_index.csv         - running append-only index history
    data/raw/run_status.txt          - last run's outcome, for the Sheets
                                        heartbeat step (built later)

Design notes:
- Retry once after a delay if either source is missing today's data - this
  covers the case where our 6PM run lands just before the upstream sources
  finish updating.
- Never silently fall back to yesterday's data. If still missing after
  retry, we flag loudly (non-zero exit code + clear status file) rather
  than pretending nothing happened.
- Zero/blank close or zero volume rows are dropped from the stock data
  before saving, not treated as real zero prices - these are typically
  suspended/halted symbols for the day, not a real Rs 0 close.
"""

import sys
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
import pandas as pd

# Reuse the two already-tested fetchers
from fetch_stock_data import fetch_stock_csv, npt_today
from fetch_index_data import fetch_nepse_index

RETRY_DELAY_SECONDS = 35 * 60  # 35 min, mid-point of the spec's 30-45 min window

DATA_DIR = Path("data/raw")
STOCKS_DIR = DATA_DIR / "stocks"
INDEX_FILE = DATA_DIR / "nepse_index.csv"
STATUS_FILE = DATA_DIR / "run_status.txt"


def fetch_with_retry(fetch_fn, label, *args):
    """
    Calls fetch_fn(*args) -> (data, status_or_none).
    Retries once after RETRY_DELAY_SECONDS if the first attempt fails,
    including if it raises an exception (e.g. site layout changed) -
    a crash here should degrade to a flagged failure, not take down
    the whole run and skip the status file.
    Returns (data, ok: bool, message: str).
    """
    result, err = _try_fetch(fetch_fn, args)
    if err is None and _is_success(result):
        return result, True, f"{label}: ok on first attempt"

    reason = f" ({err})" if err else " (no data returned)"
    print(f"[{label}] not available yet{reason}, waiting {RETRY_DELAY_SECONDS // 60} min before retry...")
    time.sleep(RETRY_DELAY_SECONDS)

    result, err = _try_fetch(fetch_fn, args)
    if err is None and _is_success(result):
        return result, True, f"{label}: ok on retry"

    reason = f" ({err})" if err else ""
    return result, False, f"{label}: FAILED after retry{reason}"


def _try_fetch(fetch_fn, args):
    """Runs fetch_fn(*args), converting any exception into (None, error_message)."""
    try:
        return fetch_fn(*args), None
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def _is_success(result):
    # fetch_stock_csv returns (df, status_str); fetch_nepse_index returns a dict directly.
    if isinstance(result, tuple):
        _, status = result
        return status == "ok"
    return isinstance(result, dict)


def filter_stock_data(df):
    """
    Drops rows with zero/blank Close or zero Volume - these represent
    suspended/halted symbols for the day, not real zero prices.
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
    print(f"=== Daily pull for {today} (NPT) ===")

    messages = []

    # --- Stock data ---
    (stock_result, stock_ok, stock_msg) = fetch_with_retry(fetch_stock_csv, "stocks", today)
    messages.append(stock_msg)
    stock_df = stock_result[0] if stock_result else None

    stock_dropped = []
    if stock_ok and stock_df is not None:
        stock_df, stock_dropped = filter_stock_data(stock_df)
        out_path = STOCKS_DIR / f"{today}.csv"
        stock_df.to_csv(out_path, index=False)
        print(f"  wrote {len(stock_df)} rows to {out_path} "
              f"({len(stock_dropped)} symbols dropped: zero close/volume)")
        if stock_dropped:
            print(f"  dropped symbols: {stock_dropped}")

    # --- Index data ---
    (index_result, index_ok, index_msg) = fetch_with_retry(fetch_nepse_index, "index")
    messages.append(index_msg)

    if index_ok:
        row = index_result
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
        f"stock_fetch: {'OK' if stock_ok else 'FAILED'}",
        f"index_fetch: {'OK' if index_ok else 'FAILED'}",
        f"overall: {'OK' if overall_ok else 'NEEDS ATTENTION'}",
    ]
    STATUS_FILE.write_text("\n".join(status_lines) + "\n")

    print("\n".join(messages))
    print("\n--- STATUS ---")
    print("\n".join(status_lines))

    if not overall_ok:
        sys.exit(1)  # non-zero exit -> GitHub Actions marks the run as failed -> triggers email alert


if __name__ == "__main__":
    run()
