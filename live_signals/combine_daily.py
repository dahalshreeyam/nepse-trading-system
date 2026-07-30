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
from datetime import datetime, timezone, timedelta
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


CLASSIFICATION_FILE = Path("config/instrument_classification.csv")

DUPLICATE_MATCH_THRESHOLD = 0.99  # confirmed clean bimodal split via the historical
                                    # archive check: genuine trading days show ~0%
                                    # day-over-day identical match, stale carry-
                                    # forward duplicates show ~100% - nothing in
                                    # between, so this threshold is safe and exact


def _with_clean_cols(df):
    df = df.copy()
    df["Symbol"] = df["Symbol"].astype(str).str.strip()
    df["Close_clean"] = pd.to_numeric(df["Close"].astype(str).str.replace(",", ""), errors="coerce")
    df["Vol_clean"] = pd.to_numeric(df["Vol"].astype(str).str.replace(",", ""), errors="coerce")
    return df


def is_stale_duplicate(cur_df, prev_df):
    """
    Compares a day's raw data against the previous trading day's raw data.
    Catches the case where the upstream source re-shows the last session's
    data verbatim on a day NEPSE is actually closed (confirmed historical
    behavior pre-June-29-2026, before the upstream scraper's own dedup fix).
    Used both by the historical backfill AND the live daily pull - the live
    pull currently benefits from upstream's own fix, but this gives us
    independent protection in case that fix ever regresses or misses an
    edge case, rather than relying entirely on a third party.
    """
    if prev_df is None:
        return False
    cur = _with_clean_cols(cur_df).set_index("Symbol")[["Close_clean", "Vol_clean"]]
    prev = _with_clean_cols(prev_df).set_index("Symbol")[["Close_clean", "Vol_clean"]]
    common = cur.index.intersection(prev.index)
    if len(common) == 0:
        return False
    match = (cur.loc[common, "Close_clean"] == prev.loc[common, "Close_clean"]) & \
            (cur.loc[common, "Vol_clean"] == prev.loc[common, "Vol_clean"])
    return match.mean() >= DUPLICATE_MATCH_THRESHOLD


def get_most_recent_raw(before_date, lookback_days=10):
    """
    Fetches the most recent available raw stock CSV strictly before
    before_date, trying up to lookback_days calendar days back. Used as
    the comparison baseline for the stale-duplicate check on the live
    daily pull.
    """
    for i in range(1, lookback_days + 1):
        candidate_date = before_date - timedelta(days=i)
        df, status = fetch_stock_csv(candidate_date)
        if status == "ok":
            return df
    return None


def load_universe():
    """
    Loads the authoritative ordinary-equity universe (291 symbols as of the
    original backtest cleanup work). This replaces guessing universe
    membership from same-day zero-volume behavior, which was found to
    incorrectly exclude ~48 real equities that simply had no trades on a
    given test day.
    """
    if not CLASSIFICATION_FILE.exists():
        raise FileNotFoundError(
            f"{CLASSIFICATION_FILE} not found - this is required for correct "
            f"universe filtering, not optional."
        )
    df = pd.read_csv(CLASSIFICATION_FILE)
    included = set(df[df["include_in_universe"] == True]["symbol"])
    return included


def filter_stock_data(df, universe):
    """
    Two separate filters, not one:
    1. Universe membership (permanent) - keep only symbols in the real,
       pre-validated ordinary-equity universe. This is a classification
       decision, not a data-quality one.
    2. Same-day liquidity flag - within that universe, a zero/blank close
       or zero volume for THIS day means no trade happened (halt, thin
       liquidity, etc.) - flagged so it doesn't corrupt that day's
       SMA/RS/breadth math, but the symbol stays in the universe for
       future days.
    Returns (clean_df, excluded_not_in_universe: list, flagged_no_trade: list).
    """
    df = df.copy()
    before = set(df["Symbol"])

    in_universe = df[df["Symbol"].isin(universe)]
    excluded = sorted(before - set(in_universe["Symbol"]))

    in_universe = in_universe.copy()
    in_universe["Open"] = pd.to_numeric(in_universe["Open"].astype(str).str.replace(",", ""), errors="coerce")
    in_universe["High"] = pd.to_numeric(in_universe["High"].astype(str).str.replace(",", ""), errors="coerce")
    in_universe["Low"] = pd.to_numeric(in_universe["Low"].astype(str).str.replace(",", ""), errors="coerce")
    in_universe["Close"] = pd.to_numeric(in_universe["Close"].astype(str).str.replace(",", ""), errors="coerce")
    in_universe["Vol"] = pd.to_numeric(in_universe["Vol"].astype(str).str.replace(",", ""), errors="coerce")

    no_trade_mask = in_universe["Close"].isna() | (in_universe["Close"] <= 0) | in_universe["Vol"].isna() | (in_universe["Vol"] <= 0)
    flagged = sorted(in_universe[no_trade_mask]["Symbol"])
    clean = in_universe[~no_trade_mask]

    return clean, excluded, flagged


def run():
    STOCKS_DIR.mkdir(parents=True, exist_ok=True)
    today = npt_today()
    attempt_label = "FINAL attempt (6:45 PM run)" if FINAL_ATTEMPT else "first attempt (6:00 PM run)"
    print(f"=== Daily pull for {today} (NPT) - {attempt_label} ===")

    messages = []

    # --- Stock data ---
    stock_df, stock_ok, stock_msg = try_once(fetch_stock_csv, "stocks", today)

    stock_dropped = []
    if stock_ok:
        if is_stale_duplicate(stock_df, get_most_recent_raw(today)):
            print(f"  stocks: fetched data for {today} is a stale carry-forward "
                  f"duplicate of a prior session (independent check, separate "
                  f"from upstream's own dedup) - treating as market-closed, "
                  f"not writing a file")
            stock_ok = False
            stock_msg = "stocks: not available (stale duplicate detected)"
        else:
            universe = load_universe()
            stock_df, excluded, flagged = filter_stock_data(stock_df, universe)
            out_path = STOCKS_DIR / f"{today}.csv"
            stock_df.to_csv(out_path, index=False)
            print(f"  wrote {len(stock_df)} rows to {out_path}")
            print(f"  ({len(excluded)} symbols not in ordinary-equity universe, excluded)")
            if flagged:
                print(f"  ({len(flagged)} in-universe symbols had no trade today, flagged/skipped: {flagged})")

    messages.append(stock_msg)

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
