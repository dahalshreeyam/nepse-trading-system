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

REFERENCE_DIR = Path("reference_data")


def find_source_file():
    """
    Finds any nepsealpha export CSV in reference_data/, rather than
    requiring an exact hardcoded filename - re-exports for filling a
    gap will have a different date range baked into their filename
    each time, so matching by pattern avoids needing to rename the
    file to some fixed name before every run.
    """
    matches = sorted(REFERENCE_DIR.glob("nepsealpha_export_price_NEPSE_*.csv"))
    if not matches:
        raise FileNotFoundError(
            f"No nepsealpha export file found in {REFERENCE_DIR}/ - "
            f"expected a filename starting with 'nepsealpha_export_price_NEPSE_'."
        )
    if len(matches) > 1:
        print(f"Warning: found {len(matches)} matching files, using the most "
              f"recently modified one: {max(matches, key=lambda f: f.stat().st_mtime).name}")
        return max(matches, key=lambda f: f.stat().st_mtime)
    return matches[0]


INDEX_FILE = Path("data/raw/nepse_index.csv")


def run():
    source_file = find_source_file()
    print(f"Using source file: {source_file.name}")
    src = pd.read_csv(source_file)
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
