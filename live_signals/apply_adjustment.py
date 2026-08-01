"""
Applies the hybrid price-adjustment methodology (primary method from the
spec) on top of the raw filtered data in data/raw/stocks/, producing a
separate adjusted layer in data/adjusted/stocks/.

Raw data is left untouched - adjusted is a derived, fully regenerable
layer. This means you can always safely re-run this script after adding
new anchors to config/anchor_prices.csv without any risk to the raw
archive underneath it.

Methodology (matches the locked spec):
- For each symbol, you provide one or more "anchors": a date, plus
  nepsealpha's adjusted close and our own raw close on that same date.
  adjustment_factor = nepsealpha_adjusted_close / our_raw_close
- All raw prices BEFORE that anchor date get multiplied by that factor.
- Multiple corporate actions over time compound correctly: for a given
  historical price date, we multiply together the factors of every
  anchor whose date comes AFTER it (since each such action requires
  re-stating earlier prices on the current share-count basis).
- If a symbol has no anchor at all, its factor is 1.0 everywhere - the
  system must never break or block on missing corporate-action data,
  per the spec. This is the seeded default until the manual triage
  (comparing nepsealpha's adjusted vs unadjusted charts since ~April
  2025) populates real anchors.
- Only Open/High/Low/Close get adjusted - Volume is left as-is.
"""

from pathlib import Path
from collections import defaultdict
from datetime import datetime
import pandas as pd

RAW_DIR = Path("data/raw/stocks")
ADJUSTED_DIR = Path("data/adjusted/stocks")
ANCHOR_FILE = Path("config/anchor_prices.csv")

PRICE_COLS = ["Open", "High", "Low", "Close"]


def load_anchors():
    """
    Returns {symbol: [(anchor_date, factor), ...]} sorted by anchor_date.
    Returns an empty dict (i.e. no adjustments anywhere) if the anchor
    file is missing or empty - this is the correct, safe default, not
    an error condition.
    """
    if not ANCHOR_FILE.exists():
        print(f"No {ANCHOR_FILE} found - proceeding with zero adjustments (factor 1.0 everywhere).")
        return {}

    df = pd.read_csv(ANCHOR_FILE)
    if df.empty:
        print(f"{ANCHOR_FILE} is empty - proceeding with zero adjustments (factor 1.0 everywhere).")
        return {}

    df["anchor_date"] = pd.to_datetime(df["anchor_date"]).dt.date
    df["factor"] = df["nepsealpha_adjusted_close"] / df["our_raw_close"]

    anchors = defaultdict(list)
    for _, row in df.iterrows():
        anchors[row["symbol"]].append((row["anchor_date"], row["factor"]))

    for symbol in anchors:
        anchors[symbol].sort(key=lambda x: x[0])

    return dict(anchors)


def get_factor(symbol, price_date, anchors):
    """
    Cumulative adjustment factor for a given symbol on a given historical
    date: product of every anchor's factor where price_date is strictly
    before that anchor's date (i.e. this price predates that corporate
    action and needs restating onto the current basis).
    """
    if symbol not in anchors:
        return 1.0
    factor = 1.0
    for anchor_date, f in anchors[symbol]:
        if price_date < anchor_date:
            factor *= f
    return factor


def adjust_day(df, day_date, anchors):
    df = df.copy()
    factors = df["Symbol"].apply(lambda s: get_factor(s, day_date, anchors))
    for col in PRICE_COLS:
        df[col] = pd.to_numeric(df[col].astype(str).str.replace(",", ""), errors="coerce") * factors
    return df


def prune_orphaned_adjusted_files():
    """
    Deletes any file in ADJUSTED_DIR that doesn't have a corresponding
    file in RAW_DIR. This matters because apply_adjustment only ever
    writes/overwrites - it never deletes - so if a raw file is later
    removed (e.g. by the stale-duplicate cleanup in backfill_historical.py),
    its adjusted counterpart would otherwise linger forever as an orphaned,
    stale file that still gets picked up by anything reading this folder.
    """
    if not ADJUSTED_DIR.exists():
        return 0
    raw_dates = {f.name for f in RAW_DIR.glob("*.csv")}
    adjusted_files = list(ADJUSTED_DIR.glob("*.csv"))
    orphaned = [f for f in adjusted_files if f.name not in raw_dates]

    for f in orphaned:
        f.unlink()

    return len(orphaned)


def run():
    ADJUSTED_DIR.mkdir(parents=True, exist_ok=True)
    anchors = load_anchors()
    print(f"Loaded anchors for {len(anchors)} symbol(s).")

    orphaned_count = prune_orphaned_adjusted_files()
    print(f"Pruned {orphaned_count} orphaned adjusted file(s) with no matching raw file.")

    raw_files = sorted(RAW_DIR.glob("*.csv"))
    print(f"Found {len(raw_files)} raw daily files.")

    written, failed = 0, 0
    for fpath in raw_files:
        try:
            day_date = datetime.strptime(fpath.stem, "%Y-%m-%d").date()
        except ValueError:
            print(f"  skipping unrecognized filename: {fpath.name}")
            continue

        try:
            df = pd.read_csv(fpath)
            adjusted = adjust_day(df, day_date, anchors)
            out_path = ADJUSTED_DIR / fpath.name
            adjusted.to_csv(out_path, index=False)
            written += 1
        except Exception as e:
            print(f"  FAILED on {fpath.name}: {type(e).__name__}: {e}")
            failed += 1

    print(f"\nWrote {written} adjusted files, {failed} failures.")
    if failed > 0:
        raise SystemExit(f"{failed} files failed - check log above.")


if __name__ == "__main__":
    run()
