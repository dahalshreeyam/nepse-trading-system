"""
clean_and_append.py
Takes today's raw fetch and safely merges it into the maintained database:
  1. Skip phantom (non-trading) days - exact duplicate of previous close
  2. Flag corporate-action-implausible price jumps for manual review
  3. Auto-onboard any symbol not yet in our classification config
  4. Append clean rows to data/nepse_daily_panel.csv and data/nepse_index.csv

Run immediately after fetch_daily.py, same daily workflow.
"""
import json
import os
import csv
from datetime import datetime

RAW_DIR = "raw"
DATA_DIR = "data"
CONFIG_DIR = "config"
FLAGS_DIR = "data/flags"
os.makedirs(FLAGS_DIR, exist_ok=True)

PANEL_PATH = os.path.join(DATA_DIR, "nepse_daily_panel.csv")
INDEX_PATH = os.path.join(DATA_DIR, "nepse_index.csv")
CLASSIFICATION_PATH = os.path.join(CONFIG_DIR, "instrument_classification.csv")
CORP_ACTION_HISTORY_PATH = os.path.join(CONFIG_DIR, "corporate_action_history.csv")

# Circuit band changed ~2026-04-20 from 10% to 15% (per strategy discussion)
CIRCUIT_CHANGE_DATE = datetime(2026, 4, 20)
CIRCUIT_PRE = 10.5
CIRCUIT_POST = 15.5


def load_classification():
    known = {}
    if os.path.exists(CLASSIFICATION_PATH):
        with open(CLASSIFICATION_PATH, newline="") as f:
            for row in csv.DictReader(f):
                known[row["symbol"]] = row
    return known


def load_last_known_prices():
    """Load the most recent close price per symbol from the existing panel,
    to detect phantom days and corporate-action jumps. Also tracks the most
    recent date on file per symbol, to distinguish 'we already have this date'
    (just a re-fetch, not a real event) from 'genuine non-trading repeat'."""
    last_close = {}
    last_date = {}
    if not os.path.exists(PANEL_PATH):
        return last_close, last_date
    with open(PANEL_PATH, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            sym = row["symbol"]
            last_close[sym] = row
            last_date[sym] = row["date"]
    return last_close, last_date


def main():
    stocks_path = os.path.join(RAW_DIR, "latest_stocks.json")
    if not os.path.exists(stocks_path):
        print("No raw stock data found - did fetch_daily.py run first?")
        return

    with open(stocks_path) as f:
        payload = json.load(f)

    today = payload["date"]
    rows = payload["rows"]
    classification = load_classification()
    last_known, last_date = load_last_known_prices()

    new_panel_rows = []
    new_symbols = []
    corp_action_flags = []
    phantom_count = 0
    already_present_count = 0

    today_dt = datetime.strptime(today, "%Y-%m-%d")
    circuit_threshold = CIRCUIT_PRE if today_dt < CIRCUIT_CHANGE_DATE else CIRCUIT_POST

    for r in rows:
        sym = r["symbol"]
        o, h, l, c, vol = r.get("open"), r.get("high"), r.get("low"), r.get("close"), r.get("vol")

        # 1. New-symbol auto-onboarding
        if sym not in classification:
            new_symbols.append(sym)
            classification[sym] = {"symbol": sym, "category": "ordinary_equity", "include_in_universe": "True"}

        # 1b. Already-have-this-date check - a re-fetch of a date we already hold,
        # not a genuine new trading day or a non-trading phantom repeat.
        if last_date.get(sym) == today:
            already_present_count += 1
            continue

        prev = last_known.get(sym)

        # 2. Phantom (non-trading) day check
        if prev is not None:
            try:
                is_phantom = (
                    float(prev["open"]) == float(o) and float(prev["high"]) == float(h) and
                    float(prev["low"]) == float(l) and float(prev["close"]) == float(c) and
                    float(prev["volume"]) == float(vol)
                )
            except (ValueError, TypeError, KeyError):
                is_phantom = False
            if is_phantom:
                phantom_count += 1
                continue  # skip appending this row entirely

            # 3. Corporate-action-implausible jump check
            try:
                prev_close = float(prev["close"])
                pct_change = (float(c) - prev_close) / prev_close * 100
                if abs(pct_change) > circuit_threshold:
                    corp_action_flags.append({
                        "symbol": sym, "date": today, "prior_close": prev_close,
                        "close": c, "pct_change": round(pct_change, 2),
                    })
            except (ValueError, TypeError, ZeroDivisionError):
                pass

        new_panel_rows.append({
            "symbol": sym, "date": today, "open": o, "high": h, "low": l, "close": c,
            "volume": vol, "prev_close": r.get("prevClose"), "turnover": r.get("turnover"),
            "transactions": r.get("trans"),
        })

    # Append to main panel CSV
    if new_panel_rows:
        file_exists = os.path.exists(PANEL_PATH)
        with open(PANEL_PATH, "a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(new_panel_rows[0].keys()))
            if not file_exists:
                writer.writeheader()
            writer.writerows(new_panel_rows)

    # Update classification config with any newly onboarded symbols
    if new_symbols:
        with open(CLASSIFICATION_PATH, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["symbol", "category", "include_in_universe"])
            writer.writeheader()
            for sym in sorted(classification.keys()):
                row = classification[sym]
                writer.writerow({"symbol": sym, "category": row["category"], "include_in_universe": row["include_in_universe"]})
        # also log them for manual review
        review_path = os.path.join(FLAGS_DIR, "new_symbols_pending_review.csv")
        file_exists = os.path.exists(review_path)
        with open(review_path, "a", newline="") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["symbol", "first_seen_date"])
            for sym in new_symbols:
                writer.writerow([sym, today])

    # Log corporate-action flags for manual review
    if corp_action_flags:
        flags_path = os.path.join(FLAGS_DIR, "corporate_action_flags.csv")
        file_exists = os.path.exists(flags_path)
        with open(flags_path, "a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["symbol", "date", "prior_close", "close", "pct_change"])
            if not file_exists:
                writer.writeheader()
            writer.writerows(corp_action_flags)

    print(f"Date: {today}")
    print(f"Rows appended: {len(new_panel_rows)}")
    print(f"Already up to date (date already on file) skipped: {already_present_count}")
    print(f"Phantom (non-trading) days skipped: {phantom_count}")
    print(f"New symbols auto-onboarded: {len(new_symbols)} -> {new_symbols}")
    print(f"Corporate-action flags raised: {len(corp_action_flags)} -> {[f['symbol'] for f in corp_action_flags]}")

    # --- NEPSE Index ---
    index_path_raw = os.path.join(RAW_DIR, "latest_index.json")
    if os.path.exists(index_path_raw):
        with open(index_path_raw) as f:
            idx = json.load(f)

        # The nepse library's getNepseIndex() appears to return a list (likely all
        # sub-indices: NEPSE, Sensitive, Float, Banking, etc.) rather than a single
        # dict for just the main index. Find the right entry defensively.
        nepse_entry = None
        if isinstance(idx, list):
            for item in idx:
                if not isinstance(item, dict):
                    continue
                name_field = str(item.get("index") or item.get("indexName") or item.get("name") or "")
                if name_field.strip().lower() in ("nepse", "nepse index"):
                    nepse_entry = item
                    break
            if nepse_entry is None:
                print(f"WARNING: could not find a 'NEPSE' entry in the index list. "
                      f"Raw structure (first item) for debugging: {idx[0] if idx else 'EMPTY LIST'}")
        elif isinstance(idx, dict):
            nepse_entry = idx
        else:
            print(f"WARNING: unexpected index response type: {type(idx)}. Raw: {idx}")

        if nepse_entry is not None:
            file_exists = os.path.exists(INDEX_PATH)
            with open(INDEX_PATH, "a", newline="") as f:
                writer = csv.writer(f)
                if not file_exists:
                    writer.writerow(["Symbol", "Date", "Open", "High", "Low", "Close", "Percent Change", "Volume", "Turn Over"])
                # Trying common field name variants defensively since exact schema
                # wasn't confirmed before this first live run.
                o = nepse_entry.get("open") or nepse_entry.get("indexOpen")
                h = nepse_entry.get("high") or nepse_entry.get("indexHigh") or nepse_entry.get("high52Week")
                l = nepse_entry.get("low") or nepse_entry.get("indexLow") or nepse_entry.get("low52Week")
                cl = nepse_entry.get("close") or nepse_entry.get("currentValue") or nepse_entry.get("value") or nepse_entry.get("index")
                pct = nepse_entry.get("perChange") or nepse_entry.get("percentChange") or nepse_entry.get("change") or ""
                writer.writerow(["NEPSE", today, o, h, l, cl, pct, "", ""])
            print(f"Index row appended. Parsed entry: {nepse_entry}")
        else:
            print("WARNING: index data present but NEPSE entry not identified - see raw structure above. "
                  "No index row appended today; MRS-dependent signals will be skipped for this date.")
    else:
        print("WARNING: no index data fetched today - MRS-dependent signals will be skipped for this date.")


if __name__ == "__main__":
    main()
