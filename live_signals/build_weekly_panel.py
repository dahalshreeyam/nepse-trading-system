"""
Builds weekly OHLCV bars (Sunday-Saturday convention) from the daily
adjusted per-day snapshot files, for both the stock universe and the
NEPSE index.

Why Sunday-Saturday: resilient to NEPSE's calendar shifts (Sun-Thu
trading pre-April-2026, Mon-Fri after) - a Sunday-Saturday bucket
correctly contains a full trading week under either convention without
needing to special-case the calendar change.

Critical: NEVER assumes a fixed number of trading days per week. Each
week's bar is built only from whatever daily rows actually exist for
that week - a short week (holiday-shortened) just has fewer days
contributing to that week's OHLCV, exactly as it should.

Output:
    data/weekly/stocks_weekly.csv   - long format: symbol, week_start,
                                       open, high, low, close, volume
    data/weekly/index_weekly.csv    - same shape, single "symbol"=NEPSE
"""

from pathlib import Path
from datetime import datetime, timedelta
import pandas as pd

ADJUSTED_DIR = Path("data/adjusted/stocks")
INDEX_FILE = Path("data/raw/nepse_index.csv")
WEEKLY_DIR = Path("data/weekly")


def week_start(date):
    """Sunday on/before this date - defines which week a day belongs to."""
    d = pd.Timestamp(date)
    return d - pd.Timedelta(days=(d.weekday() + 1) % 7)


def build_stock_daily_panel():
    """Reads every daily adjusted file and stacks into one long DataFrame:
    date, Symbol, Open, High, Low, Close, Vol."""
    frames = []
    for f in sorted(ADJUSTED_DIR.glob("*.csv")):
        date = datetime.strptime(f.stem, "%Y-%m-%d").date()
        df = pd.read_csv(f)
        df["date"] = date
        frames.append(df[["date", "Symbol", "Open", "High", "Low", "Close", "Vol"]])
    return pd.concat(frames, ignore_index=True)


def resample_weekly(daily_df, group_col="Symbol"):
    """
    Resamples a long daily panel into weekly OHLCV bars.
    Open = first trading day's open that week
    High = max high that week
    Low  = min low that week
    Close = last trading day's close that week
    Volume = sum of volume that week
    """
    df = daily_df.copy()
    df["week_start"] = df["date"].apply(week_start)
    df = df.sort_values(["date"])

    agg = df.groupby([group_col, "week_start"]).agg(
        open=("Open", "first"),
        high=("High", "max"),
        low=("Low", "min"),
        close=("Close", "last"),
        volume=("Vol", "sum"),
        days_in_week=("date", "count"),
    ).reset_index()

    return agg


def build_index_weekly():
    df = pd.read_csv(INDEX_FILE)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df = df.rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close"})
    df["Vol"] = 0  # index has no volume concept in our data; not used by
                    # the index's own indicators (only close matters for
                    # its 30-week SMA), kept as a column for schema parity
    df["Symbol"] = "NEPSE"
    weekly = resample_weekly(df[["date", "Symbol", "Open", "High", "Low", "Close", "Vol"]])
    return weekly


def run():
    WEEKLY_DIR.mkdir(parents=True, exist_ok=True)

    print("Building stock daily panel from adjusted data...")
    stock_daily = build_stock_daily_panel()
    print(f"  {len(stock_daily)} daily rows across {stock_daily['Symbol'].nunique()} symbols")

    print("Resampling to weekly bars...")
    stock_weekly = resample_weekly(stock_daily)
    stock_weekly.to_csv(WEEKLY_DIR / "stocks_weekly.csv", index=False)
    print(f"  wrote {len(stock_weekly)} weekly bars to {WEEKLY_DIR / 'stocks_weekly.csv'}")

    print("Building index weekly bars...")
    index_weekly = build_index_weekly()
    index_weekly.to_csv(WEEKLY_DIR / "index_weekly.csv", index=False)
    print(f"  wrote {len(index_weekly)} weekly bars to {WEEKLY_DIR / 'index_weekly.csv'}")


if __name__ == "__main__":
    run()
