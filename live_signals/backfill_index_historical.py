"""
One-time backfill: merges the validated nepsealpha-sourced historical
NEPSE index data (2024-06-02 through 2026-07-24, cross-validated earlier
against our own live scraper - exact match confirmed on overlapping
dates) into data/raw/nepse_index.csv, so the Mansfield RS (52-week
smoothing) and NEPSE-index-30-week-SMA calculations have enough history
to work with, not just the few days the live daily pipeline has
collected so far.

Idempotent: skips any date already present in the existing file, so
this is safe to re-run and won't touch what the live pipeline has
already correctly collected.
"""

from pathlib import Path
import pandas as pd

NEPSEALPHA_SOURCE = Path("reference_data/nepsealpha_export_price_NEPSE_2024-06-01_2026-07-26_adjusted.csv")
INDEX_FILE = Path("data/raw/nepse_index.csv")


def run():
    src = pd.read_csv(NEPSEALPHA_SOURCE)
    src.columns = [c.strip() for c in src.columns]
    src["Date"] = pd.to_datetime(src["Date"]).dt.date
    src = src.sort_values("Date").reset_index(drop=True)

    # Compute point_change / pct_change from consecutive closes, matching
    # the schema our own live scraper's rows use.
    src["point_change"] = src["Close"].diff()
    src["pct_change"] = (src["point_change"] / src["Close"].shift(1) * 100).round(2)

    existing_dates = set()
    if INDEX_FILE.exists():
        existing = pd.read_csv(INDEX_FILE)
        existing_dates = set(pd.to_datetime(existing["date"]).dt.date)
        print(f"Existing file has {len(existing_dates)} dates already "
              f"(from {min(existing_dates)} to {max(existing_dates)}).")
    else:
        print("No existing index file found - creating fresh.")

    new_rows = src[~src["Date"].isin(existing_dates)]
    print(f"Source has {len(src)} total dates, {len(new_rows)} are new (not already present).")

    if len(new_rows) == 0:
        print("Nothing to add.")
        return

    write_header = not INDEX_FILE.exists()
    INDEX_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(INDEX_FILE, "a") as f:
        if write_header:
            f.write("date,open,high,low,close,point_change,pct_change\n")
        for _, row in new_rows.iterrows():
            pc = "" if pd.isna(row["point_change"]) else row["point_change"]
            pct = "" if pd.isna(row["pct_change"]) else row["pct_change"]
            f.write(f"{row['Date']},{row['Open']},{row['High']},{row['Low']},"
                    f"{row['Close']},{pc},{pct}\n")

    print(f"Appended {len(new_rows)} rows to {INDEX_FILE}.")

    # Re-sort the whole file by date, since we appended at the end but the
    # backfilled historical rows belong earlier than whatever the live
    # pipeline already collected.
    final = pd.read_csv(INDEX_FILE)
    final["date_parsed"] = pd.to_datetime(final["date"])
    final = final.sort_values("date_parsed").drop(columns="date_parsed")
    final.to_csv(INDEX_FILE, index=False)
    print(f"Re-sorted {len(final)} total rows by date.")


if __name__ == "__main__":
    run()
