"""
Computes all indicators needed for the locked Weinstein strategy rules,
on top of the weekly OHLCV panels.

Per-symbol indicators (stocks_weekly.csv + index_weekly.csv):
- sma30: 30-week simple moving average of Close
- sma30_pct_chg_8wk: % change in sma30 vs 8 weeks ago (for the "not
  declining more than 3% over trailing 8 weeks" condition, checked on
  both individual stocks' own SMA and the index's own SMA)
- vol_avg_10wk: trailing 10-week average volume, EXCLUDING the current
  week (per spec: "avg excludes current week")

Mansfield RS (stocks only, vs the real NEPSE index):
- rs_ratio: stock close / index close, same week
- rs_ratio_sma52: 52-week SMA of that ratio
- mansfield_rs: ((rs_ratio / rs_ratio_sma52) - 1) * 100
- rs_cross_up: True on the week Mansfield RS crosses from negative to
  positive (previous week strictly < 0, current week >= 0)

Breadth (universe-wide, one value per week):
- breadth_pct: % of the universe with Close > their own sma30 that week

Output:
    data/weekly/stocks_indicators.csv
    data/weekly/index_indicators.csv
    data/weekly/breadth.csv
"""

from pathlib import Path
import pandas as pd

WEEKLY_DIR = Path("data/weekly")


def add_sma_and_volume(df, sma_window=30, vol_window=10):
    """Adds sma{window}, its 8-week % change, and trailing volume average,
    computed independently per symbol (grouped)."""
    df = df.sort_values(["Symbol", "week_start"]).reset_index(drop=True)

    df[f"sma{sma_window}"] = (
        df.groupby("Symbol")["close"]
        .transform(lambda s: s.rolling(sma_window, min_periods=sma_window).mean())
    )
    df[f"sma{sma_window}_8wk_ago"] = (
        df.groupby("Symbol")[f"sma{sma_window}"].shift(8)
    )
    df[f"sma{sma_window}_pct_chg_8wk"] = (
        (df[f"sma{sma_window}"] - df[f"sma{sma_window}_8wk_ago"]) / df[f"sma{sma_window}_8wk_ago"]
    )

    # volume average EXCLUDES the current week - shift(1) before rolling
    df[f"vol_avg_{vol_window}wk"] = (
        df.groupby("Symbol")["volume"]
        .transform(lambda s: s.shift(1).rolling(vol_window, min_periods=vol_window).mean())
    )
    return df


def add_mansfield_rs(stocks_df, index_df, rs_window=52):
    """
    Computes Mansfield RS per symbol against the real NEPSE index.
    Merges on week_start so both series are properly aligned.
    """
    idx = index_df[["week_start", "close"]].rename(columns={"close": "index_close"})
    df = stocks_df.merge(idx, on="week_start", how="left")
    df = df.sort_values(["Symbol", "week_start"]).reset_index(drop=True)

    df["rs_ratio"] = df["close"] / df["index_close"]
    df["rs_ratio_sma52"] = (
        df.groupby("Symbol")["rs_ratio"]
        .transform(lambda s: s.rolling(rs_window, min_periods=rs_window).mean())
    )
    df["mansfield_rs"] = (df["rs_ratio"] / df["rs_ratio_sma52"] - 1) * 100

    df["mansfield_rs_prev"] = df.groupby("Symbol")["mansfield_rs"].shift(1)
    df["rs_cross_up"] = (df["mansfield_rs_prev"] < 0) & (df["mansfield_rs"] >= 0)

    return df.drop(columns=["mansfield_rs_prev"])


def compute_breadth(stocks_with_sma):
    """
    % of the universe with Close > their own 30-week SMA, per week.
    Only counts symbols where sma30 is actually available (enough
    history) - a symbol without 30 weeks of data yet doesn't count
    toward the denominator either, avoiding a false-low breadth reading
    early in the dataset.
    """
    df = stocks_with_sma.dropna(subset=["sma30"]).copy()
    df["above_sma30"] = df["close"] > df["sma30"]

    breadth = df.groupby("week_start").agg(
        n_above=("above_sma30", "sum"),
        n_total=("above_sma30", "count"),
    ).reset_index()
    breadth["breadth_pct"] = breadth["n_above"] / breadth["n_total"] * 100
    return breadth


def run():
    stocks = pd.read_csv(WEEKLY_DIR / "stocks_weekly.csv", parse_dates=["week_start"])
    index = pd.read_csv(WEEKLY_DIR / "index_weekly.csv", parse_dates=["week_start"])

    print("Computing stock SMA30 + volume average...")
    stocks = add_sma_and_volume(stocks, sma_window=30, vol_window=10)

    print("Computing index SMA30...")
    index = add_sma_and_volume(index, sma_window=30, vol_window=10)

    print("Computing Mansfield RS (52-week smoothing)...")
    stocks = add_mansfield_rs(stocks, index, rs_window=52)

    print("Computing breadth...")
    breadth = compute_breadth(stocks)

    stocks.to_csv(WEEKLY_DIR / "stocks_indicators.csv", index=False)
    index.to_csv(WEEKLY_DIR / "index_indicators.csv", index=False)
    breadth.to_csv(WEEKLY_DIR / "breadth.csv", index=False)

    print(f"\nWrote stocks_indicators.csv ({len(stocks)} rows)")
    print(f"Wrote index_indicators.csv ({len(index)} rows)")
    print(f"Wrote breadth.csv ({len(breadth)} rows)")

    n_cross = stocks["rs_cross_up"].sum()
    print(f"\nTotal RS-cross-up events across all history: {n_cross}")


if __name__ == "__main__":
    run()
