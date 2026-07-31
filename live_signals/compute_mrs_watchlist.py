"""
Standalone Mansfield RS crossover watchlist - Weinstein's own emphasis on
the RS line crossing from negative to positive territory, with NO other
conditions applied. This is deliberately decoupled from the full 5-
condition breakout system, to give a broader candidate list for manual
chart review (trendline/horizontal breakout confirmation, which can't be
easily encoded in code).

Output: data/signals/mrs_crossover_watchlist.csv, sorted latest-first.
"""

from pathlib import Path
import pandas as pd

WEEKLY_DIR = Path("data/weekly")
SIGNALS_DIR = Path("data/signals")


def run():
    stocks = pd.read_csv(WEEKLY_DIR / "stocks_indicators.csv", parse_dates=["week_start"])

    crossovers = stocks[stocks["rs_cross_up"] == True].copy()
    crossovers = crossovers[["Symbol", "week_start", "close", "mansfield_rs"]]
    crossovers = crossovers.rename(columns={
        "Symbol": "symbol",
        "week_start": "crossover_week",
        "close": "close_price",
        "mansfield_rs": "mansfield_rs_value",
    })
    crossovers = crossovers.sort_values("crossover_week", ascending=False).reset_index(drop=True)

    SIGNALS_DIR.mkdir(parents=True, exist_ok=True)
    crossovers.to_csv(SIGNALS_DIR / "mrs_crossover_watchlist.csv", index=False)

    print(f"Total MRS crossover events: {len(crossovers)}")
    print(f"Most recent: {crossovers['crossover_week'].iloc[0].date() if len(crossovers) else 'none'}")
    print(f"Wrote {SIGNALS_DIR / 'mrs_crossover_watchlist.csv'}")


if __name__ == "__main__":
    run()
