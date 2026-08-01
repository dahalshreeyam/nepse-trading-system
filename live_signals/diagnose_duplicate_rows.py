"""
Diagnostic: finds any date where a symbol appears more than once in the
adjusted daily file - this would explain a daily-row-count that exceeds
the mathematical maximum (num_files x num_unique_symbols).
"""

from pathlib import Path
import pandas as pd

ADJUSTED_DIR = Path("data/adjusted/stocks")


def run():
    total_files = 0
    total_rows = 0
    files_with_dupes = []

    for f in sorted(ADJUSTED_DIR.glob("*.csv")):
        total_files += 1
        df = pd.read_csv(f)
        total_rows += len(df)

        dupe_counts = df["Symbol"].value_counts()
        dupes = dupe_counts[dupe_counts > 1]
        if len(dupes) > 0:
            files_with_dupes.append((f.name, dict(dupes)))

    print(f"Total files: {total_files}")
    print(f"Total rows: {total_rows}")
    print(f"Files with at least one duplicated symbol: {len(files_with_dupes)}")

    if files_with_dupes:
        print("\nFirst 10 examples:")
        for fname, dupes in files_with_dupes[:10]:
            print(f"  {fname}: {dupes}")

        total_excess = sum(sum(v - 1 for v in dupes.values()) for _, dupes in files_with_dupes)
        print(f"\nTotal excess rows from duplication: {total_excess}")


if __name__ == "__main__":
    run()
