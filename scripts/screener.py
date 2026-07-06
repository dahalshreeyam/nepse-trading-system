"""
screener.py
Weekly indicator engine + entry-signal screener, run as part of the daily workflow
(indicators only actually change once a new week closes, but running daily keeps
the "current, in-progress week" view fresh for anyone checking the Sheet mid-week).

Reads:  data/nepse_daily_panel.csv, data/nepse_index.csv, config/instrument_classification.csv
Writes: data/signals/latest_signals.csv (current qualifying entries)
        data/signals/open_position_exits.csv (exit-rule checks, if a positions file exists)
"""
import pandas as pd
import os

DATA_DIR = "data"
SIGNALS_DIR = "data/signals"
os.makedirs(SIGNALS_DIR, exist_ok=True)

PANEL_PATH = os.path.join(DATA_DIR, "nepse_daily_panel.csv")
INDEX_PATH = os.path.join(DATA_DIR, "nepse_index.csv")
CLASSIFICATION_PATH = "config/instrument_classification.csv"
POSITIONS_PATH = os.path.join(DATA_DIR, "open_positions.csv")  # written by the trade journal (Phase 5)


def week_label(dates):
    dow = dates.dt.dayofweek
    days_since_sunday = (dow + 1) % 7
    return dates - pd.to_timedelta(days_since_sunday, unit="D")


def resample_weekly(df):
    df = df.copy()
    df["week"] = week_label(df["date"])
    return df.groupby("week").agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"),
        close=("close", "last"), volume=("volume", "sum"), last_date=("date", "last"),
    ).reset_index()


def compute_indicators(weekly, index_weekly):
    g = weekly.merge(index_weekly, on="week", how="left").sort_values("week").reset_index(drop=True)
    g["index_close"] = g["index_close"].ffill()

    g["ma30"] = g["close"].rolling(30).mean()
    g["ma30_8wk_ago"] = g["ma30"].shift(8)
    g["rule1_base"] = (g["ma30"] - g["ma30_8wk_ago"]) >= (-0.03 * g["ma30"])

    g["drs"] = (g["close"] / g["index_close"]) * 100
    g["rs_sma52"] = g["drs"].rolling(52).mean()
    g["mrs"] = ((g["drs"] / g["rs_sma52"]) - 1) * 100
    g["mrs_prev"] = g["mrs"].shift(1)
    g["rule2_cross"] = (g["mrs_prev"] <= 0) & (g["mrs"] > 0)

    g["vol_avg10"] = g["volume"].rolling(10).mean()
    g["rule3_volspike"] = (g["volume"] >= (1.5 * g["vol_avg10"])) & (g["vol_avg10"] > 0)

    g["prior_close"] = g["close"].shift(1)
    g["prior_low"] = g["low"].shift(1)
    g["prior_ma30"] = g["ma30"].shift(1)
    g["retrace_touch"] = (g["prior_close"] > g["prior_ma30"] * 0.98) & (g["prior_low"] <= g["prior_ma30"] * 1.02)
    g["bullish_week"] = g["close"] > g["open"]
    g["rule4_retrace"] = g["retrace_touch"] & g["bullish_week"]

    g["entry_signal"] = g["rule1_base"] & g["rule2_cross"] & g["rule3_volspike"] & g["rule4_retrace"]
    return g


def main():
    panel = pd.read_csv(PANEL_PATH, parse_dates=["date"])
    index_daily = pd.read_csv(INDEX_PATH)
    index_daily.columns = [c.strip() for c in index_daily.columns]
    index_daily["date"] = pd.to_datetime(index_daily["Date"])
    index_daily["close"] = pd.to_numeric(index_daily["Close"], errors="coerce")

    classification = pd.read_csv(CLASSIFICATION_PATH)
    universe = classification[classification["include_in_universe"].astype(str) == "True"]["symbol"].tolist()

    index_weekly = resample_weekly(index_daily.rename(columns={"close": "close_tmp"}).assign(
        open=lambda d: d["close_tmp"], high=lambda d: d["close_tmp"], low=lambda d: d["close_tmp"],
        close=lambda d: d["close_tmp"], volume=0,
    ))
    index_weekly = index_weekly.rename(columns={"close": "index_close"})[["week", "index_close"]]

    panel_universe = panel[panel["symbol"].isin(universe)].dropna(subset=["close"])

    all_signals = []
    all_current_status = []
    for sym, g in panel_universe.groupby("symbol"):
        weekly = resample_weekly(g)
        if len(weekly) < 52:
            continue  # not enough history yet for MRS(52) - matches "insufficient history" handling
        indicators = compute_indicators(weekly, index_weekly)
        indicators["symbol"] = sym
        latest = indicators.iloc[-1]
        all_current_status.append(latest)
        if bool(latest["entry_signal"]):
            all_signals.append(latest)

    if all_signals:
        signals_df = pd.DataFrame(all_signals)[
            ["symbol", "week", "last_date", "close", "mrs", "ma30", "volume", "vol_avg10"]
        ]
        signals_df.to_csv(os.path.join(SIGNALS_DIR, "latest_signals.csv"), index=False)
        print(f"Entry signals found this week: {len(signals_df)}")
        print(signals_df.to_string(index=False))
    else:
        pd.DataFrame(columns=["symbol", "week", "last_date", "close", "mrs", "ma30", "volume", "vol_avg10"]).to_csv(
            os.path.join(SIGNALS_DIR, "latest_signals.csv"), index=False)
        print("No entry signals this week.")

    # --- Exit-rule check for open positions (Phase 5 will populate open_positions.csv) ---
    if os.path.exists(POSITIONS_PATH):
        positions = pd.read_csv(POSITIONS_PATH)
        status_lookup = {row["symbol"]: row for row in all_current_status if isinstance(row, dict) or hasattr(row, "get")}
        exits_needed = []
        for _, pos in positions.iterrows():
            sym = pos["symbol"]
            latest_row = next((r for r in all_current_status if r["symbol"] == sym), None)
            if latest_row is None:
                continue
            last_close = panel_universe[panel_universe["symbol"] == sym].sort_values("date").iloc[-1]["close"]
            ma30_now = latest_row["ma30"]
            entry_price = pos["entry_price"]
            hard_stop = entry_price * 0.92
            signal_exit = last_close < ma30_now
            stop_exit = last_close <= hard_stop
            if signal_exit or stop_exit:
                exits_needed.append({
                    "symbol": sym, "entry_price": entry_price, "current_close": last_close,
                    "ma30": ma30_now, "hard_stop_level": hard_stop,
                    "reason": "stop" if stop_exit and not signal_exit else ("signal" if signal_exit and not stop_exit else "both"),
                })
        pd.DataFrame(exits_needed, columns=[
            "symbol", "entry_price", "current_close", "ma30", "hard_stop_level", "reason"
        ]).to_csv(os.path.join(SIGNALS_DIR, "open_position_exits.csv"), index=False)
        print(f"Open positions needing exit review: {len(exits_needed)}")
    else:
        print("No open_positions.csv found yet (Phase 5 trade journal not wired up) - skipping exit check.")


if __name__ == "__main__":
    main()
