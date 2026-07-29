"""
One-time (or occasionally re-run) backfill: copies the ShareSansarScraper
repo's historical daily CSVs into our own data/raw/stocks/ folder, applying
the SAME universe filtering as combine_daily.py's live daily pull - so
historical and going-forward data are built the same way, not two
different pipelines that might silently drift apart.

This is a one-off/manual job (workflow_dispatch only, no schedule) - run it
once now, and re-run harmlessly later if you ever want to re-pull the full
archive (e.g. after fixing the universe classification file - already
idempotent, since it skips dates we already have).

Design notes:
- Clones the source repo directly (via git) rather than one HTTP request
  per file - much faster for ~800+ files, and avoids hammering GitHub's
  raw-content endpoint with hundreds of individual requests.
- Skips any date we already have a file for in our own data/raw/stocks/ -
  this makes the script safe to re-run without clobbering the live
  pipeline's already-correct output for recent days.
- Does NOT do per-day verbose logging (that combine_daily.py does for a
  single day) - would be way too noisy across 800+ days. Reports
  aggregate totals only.
- Does NOT apply price adjustment - that's a separate, later step
  (apply_adjustment.py) that operates on top of this raw filtered layer.
"""

import subprocess
import shutil
from pathlib import Path
from datetime import datetime
import pandas as pd

from combine_daily import load_universe, filter_stock_data, STOCKS_DIR

DUPLICATE_MATCH_THRESHOLD = 0.99  # confirmed clean bimodal split: real trading
                                    # days show ~0% day-over-day identical match,
                                    # stale carry-forward duplicates show ~100% -
                                    # nothing in between, so this threshold is safe


def _with_clean_cols(df):
    df = df.copy()
    df["Symbol"] = df["Symbol"].astype(str).str.strip()
    df["Close_clean"] = pd.to_numeric(df["Close"].astype(str).str.replace(",", ""), errors="coerce")
    df["Vol_clean"] = pd.to_numeric(df["Vol"].astype(str).str.replace(",", ""), errors="coerce")
    return df


def is_stale_duplicate(cur_df, prev_df):
    """
    Compares today's raw data against the previous trading day's raw data.
    Pre-June-29-2026 (before the source repo's own dedup fix), the scraper
    saved a file every day regardless of whether NEPSE was actually open -
    on closed days it just re-saved the last session's data verbatim. This
    detects and flags those so they don't get treated as real trading days
    downstream (which would corrupt volume averages, SMA, and week
    boundaries in the indicator engine).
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

SOURCE_REPO_URL = "https://github.com/OmitNomis/ShareSansarScraper.git"
SOURCE_CLONE_DIR = Path("_ssscraper_clone")
SOURCE_DATA_DIR = SOURCE_CLONE_DIR / "docs" / "Data"


def clone_source_repo():
    if SOURCE_CLONE_DIR.exists():
        shutil.rmtree(SOURCE_CLONE_DIR)
    subprocess.run(
        ["git", "clone", "--depth", "1", SOURCE_REPO_URL, str(SOURCE_CLONE_DIR)],
        check=True,
    )


def parse_source_filename(fname):
    """'2024_03_04.csv' -> date(2024, 3, 4), or None if it doesn't match."""
    stem = fname.stem  # e.g. "2024_03_04"
    try:
        return datetime.strptime(stem, "%Y_%m_%d").date()
    except ValueError:
        return None


import os

FORCE = os.environ.get("FORCE_REBACKFILL", "false").lower() == "true"


def run(min_date=None):
    """
    min_date: optional date object - if given, skip any source file older
    than this (e.g. to only pull the ~60-65 week warm-up window instead of
    the full ~2.4 year archive). Default None = pull everything available.

    FORCE_REBACKFILL env var: if "true", re-processes and overwrites files
    that already exist in data/raw/stocks/ instead of skipping them. Needed
    when the filtering logic itself changes (e.g. a bug fix) and already-
    committed output needs regenerating, not just new dates appended.
    """
    STOCKS_DIR.mkdir(parents=True, exist_ok=True)
    universe = load_universe()

    print("Cloning source archive...")
    clone_source_repo()

    source_files = sorted(SOURCE_DATA_DIR.glob("*.csv"))
    print(f"Found {len(source_files)} files in source archive.")

    processed, skipped_existing, skipped_too_old, skipped_bad_name, failed, skipped_duplicate, cleaned_stale = 0, 0, 0, 0, 0, 0, 0
    total_rows_written = 0
    prev_raw_df = None  # tracks the previous day's RAW data for duplicate comparison,
                         # maintained across every file in chronological order
                         # regardless of other skip conditions below

    for fpath in source_files:
        file_date = parse_source_filename(fpath)
        if file_date is None:
            skipped_bad_name += 1
            continue

        try:
            raw_df = pd.read_csv(fpath)
        except Exception as e:
            print(f"  FAILED reading {file_date} ({fpath.name}): {type(e).__name__}: {e}")
            failed += 1
            continue

        is_dup = is_stale_duplicate(raw_df, prev_raw_df)
        prev_raw_df = raw_df  # update regardless of what happens below, to keep
                               # chronological adjacency correct for the next file

        if is_dup:
            skipped_duplicate += 1
            stale_out_path = STOCKS_DIR / f"{file_date}.csv"
            if stale_out_path.exists():
                stale_out_path.unlink()
                cleaned_stale += 1
            continue  # NEPSE was closed this day - no output file, same as a
                      # genuine holiday with no scrape at all

        if min_date is not None and file_date < min_date:
            skipped_too_old += 1
            continue

        out_path = STOCKS_DIR / f"{file_date}.csv"
        if out_path.exists() and not FORCE:
            skipped_existing += 1
            continue

        try:
            clean, excluded, flagged = filter_stock_data(raw_df, universe)
            clean.to_csv(out_path, index=False)
            total_rows_written += len(clean)
            processed += 1
        except Exception as e:
            print(f"  FAILED on {file_date} ({fpath.name}): {type(e).__name__}: {e}")
            failed += 1

    print("\n--- Backfill summary ---")
    print(f"Processed (written):     {processed}")
    print(f"Skipped (stale holiday duplicate): {skipped_duplicate}")
    print(f"  (of which, deleted a stale leftover file from an earlier run): {cleaned_stale}")
    print(f"Skipped (already exist): {skipped_existing}")
    print(f"Skipped (before min_date): {skipped_too_old}")
    print(f"Skipped (bad filename):  {skipped_bad_name}")
    print(f"Failed:                  {failed}")
    print(f"Total rows written:      {total_rows_written}")

    shutil.rmtree(SOURCE_CLONE_DIR, ignore_errors=True)

    if failed > 0:
        raise SystemExit(f"{failed} files failed to process - check log above.")


if __name__ == "__main__":
    run()
