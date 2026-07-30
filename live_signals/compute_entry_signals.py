"""
Detects Weinstein breakout entry signals - all 5 conditions must be true
on the same week (the locked, confirmed strategy spec):

1. Stock's own 30-week SMA not declining more than 3% over trailing 8 weeks
2. Mansfield RS crosses strictly negative -> positive that week
3. Week's volume >= 1.5x trailing 10-week average volume (avg excludes
   the current week)
4. NEPSE index itself above its own 30-week SMA, with that SMA also not
   declining more than 3% over trailing 8 weeks
5. Breadth filter: more than 50% of the universe above their own 30-week
   SMA that week

Execution: enter at the opening price of the week immediately following
the breakout week (no retrace wait).

A breakout in the MOST RECENT available week has no "next week" data yet
- these are flagged as pending (entry_price is null, entry_status is
"pending - awaiting next week's open") rather than silently dropped,
since this is exactly the live, actionable signal a real-time run needs
to surface.
"""

from pathlib import Path
import pandas as pd

WEEKLY_DIR = Path("data/weekly")
SIGNALS_DIR = Path("data/signals")


def run():
    stocks = pd.read_csv(WEEKLY_DIR / "stocks_indicators.csv", parse_dates=["week_start"])
    index = pd.read_csv(WEEKLY_DIR / "index_indicators.csv", parse_dates=["week_start"])
    breadth = pd.read_csv(WEEKLY_DIR / "breadth.csv", parse_dates=["week_start"])

    idx_cond = index[["week_start", "close", "sma30", "sma30_pct_chg_8wk"]].rename(
        columns={"close": "index_close_", "sma30": "index_sma30", "sma30_pct_chg_8wk": "index_sma30_pct_chg_8wk"}
    )
    idx_cond["index_above_own_sma30"] = idx_cond["index_close_"] > idx_cond["index_sma30"]
    idx_cond["index_sma30_not_declining"] = idx_cond["index_sma30_pct_chg_8wk"] > -0.03

    df = stocks.merge(idx_cond, on="week_start", how="left")
    df = df.merge(breadth[["week_start", "breadth_pct"]], on="week_start", how="left")

    df["cond1_stock_sma_not_declining"] = df["sma30_pct_chg_8wk"] > -0.03
    df["cond2_rs_cross_up"] = df["rs_cross_up"] == True
    df["cond3_volume_surge"] = df["volume"] >= 1.5 * df["vol_avg_10wk"]
    df["cond4_index_regime_ok"] = df["index_above_own_sma30"] & df["index_sma30_not_declining"]
    df["cond5_breadth_ok"] = df["breadth_pct"] > 50

    df["breakout"] = (
        df["cond1_stock_sma_not_declining"]
        & df["cond2_rs_cross_up"]
        & df["cond3_volume_surge"]
        & df["cond4_index_regime_ok"]
        & df["cond5_breadth_ok"]
    )

    breakouts = df[df["breakout"]].copy().sort_values(["Symbol", "week_start"]).reset_index(drop=True)

    # find each breakout's entry price: the NEXT week's open, for that same symbol
    df_sorted = df.sort_values(["Symbol", "week_start"]).reset_index(drop=True)
    df_sorted["next_week_start"] = df_sorted.groupby("Symbol")["week_start"].shift(-1)
    df_sorted["next_week_open"] = df_sorted.groupby("Symbol")["open"].shift(-1)

    breakouts = breakouts.merge(
        df_sorted[["Symbol", "week_start", "next_week_start", "next_week_open"]],
        on=["Symbol", "week_start"], how="left"
    )

    breakouts["entry_status"] = breakouts["next_week_open"].apply(
        lambda x: "confirmed" if pd.notna(x) else "pending - awaiting next week's open"
    )
    breakouts["entry_price"] = breakouts["next_week_open"]
    breakouts["entry_week"] = breakouts["next_week_start"]

    out_cols = ["Symbol", "week_start", "close", "entry_week", "entry_price", "entry_status",
                "mansfield_rs", "volume", "vol_avg_10wk", "breadth_pct"]
    result = breakouts[out_cols].rename(columns={"week_start": "breakout_week", "close": "breakout_week_close"})

    SIGNALS_DIR.mkdir(parents=True, exist_ok=True)
    result.to_csv(SIGNALS_DIR / "entry_signals.csv", index=False)

    print(f"Total breakout events found across all history: {len(result)}")
    print(f"  confirmed (have next-week open): {(result['entry_status']=='confirmed').sum()}")
    print(f"  pending (awaiting next week): {(result['entry_status']!='confirmed').sum()}")
    print(f"\nWrote {SIGNALS_DIR / 'entry_signals.csv'}")


if __name__ == "__main__":
    run()
