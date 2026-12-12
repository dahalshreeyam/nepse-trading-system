"""Daily NEPSE price handling.

Source: the public ShareSansar scraper CSVs (one file per trading day, all
listed symbols). We keep ONE small file, data/last_prices.csv, holding the most
recent traded row per symbol. Prices are used exactly as published (unadjusted):
the user judges corporate events manually.

The sync is self-healing: every run fetches every date between the latest
stored session and today, so a missed run or delayed upstream file is filled in
automatically on the next run.
"""
import csv
import io
import os
from datetime import date, datetime, timedelta, timezone

import requests

RAW_BASE = "https://raw.githubusercontent.com/OmitNomis/ShareSansarScraper/master/docs/Data"
NPT = timezone(timedelta(hours=5, minutes=45))
LAST_PRICES_PATH = os.path.join("data", "last_prices.csv")
FIELDS = ["symbol", "date", "open", "high", "low", "close", "prev_close", "volume"]
BOOTSTRAP_DAYS = 45      # first run / very old file: how far back to look
MAX_LOOKBACK_DAYS = 45   # never fetch further back than this in one run
STALE_DUP_THRESHOLD = 0.99


def npt_now():
    return datetime.now(NPT)


def effective_today(now=None):
    """Today's market date in Nepal. Before noon NPT we are still processing the
    previous day's session (runs are sometimes delayed to the next morning)."""
    now = now or npt_now()
    d = now.date()
    return d - timedelta(days=1) if now.hour < 12 else d


# ---------------------------------------------------------------- parsing
def _num(value):
    if value is None:
        return None
    s = str(value).replace(",", "").strip()
    if s in ("", "-", "nan", "NaN", "None"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _pick(header, *candidates):
    lowered = {h.strip().lower(): h for h in header}
    for c in candidates:
        if c.lower() in lowered:
            return lowered[c.lower()]
    return None


def parse_day(text, session_date):
    """Parse one upstream CSV into a list of dict rows (traded symbols only)."""
    reader = csv.DictReader(io.StringIO(text))
    header = reader.fieldnames or []
    col = {
        "symbol": _pick(header, "Symbol"),
        "open": _pick(header, "Open"),
        "high": _pick(header, "High"),
        "low": _pick(header, "Low"),
        "close": _pick(header, "Close"),
        "volume": _pick(header, "Vol", "Volume"),
        "prev_close": _pick(header, "Prev. Close", "Prev Close", "Previous Close"),
    }
    missing = [k for k in ("symbol", "open", "high", "low", "close", "volume") if col[k] is None]
    if missing:
        raise ValueError(f"upstream file is missing expected columns: {missing}")
    rows = []
    for rec in reader:
        symbol = (rec.get(col["symbol"]) or "").strip().upper()
        close = _num(rec.get(col["close"]))
        volume = _num(rec.get(col["volume"]))
        if not symbol or not close or close <= 0 or not volume or volume <= 0:
            continue  # did not trade that day
        rows.append({
            "symbol": symbol,
            "date": session_date.isoformat(),
            "open": _num(rec.get(col["open"])) or close,
            "high": _num(rec.get(col["high"])) or close,
            "low": _num(rec.get(col["low"])) or close,
            "close": close,
            "prev_close": _num(rec.get(col["prev_close"])) if col["prev_close"] else None,
            "volume": volume,
        })
    return rows


def fetch_day(session_date, timeout=30):
    """Return (text, status). status: 'ok' | 'not_found' | 'error: ...'."""
    url = f"{RAW_BASE}/{session_date.strftime('%Y_%m_%d')}.csv"
    try:
        resp = requests.get(url, timeout=timeout)
    except requests.RequestException as exc:
        return None, f"error: request failed ({type(exc).__name__})"
    if resp.status_code == 404:
        return None, "not_found"
    if resp.status_code != 200:
        return None, f"error: status {resp.status_code}"
    return resp.text, "ok"


# ---------------------------------------------------------------- storage
def load_last_prices(path=LAST_PRICES_PATH):
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, newline="") as fh:
        for rec in csv.DictReader(fh):
            out[rec["symbol"]] = {
                "symbol": rec["symbol"],
                "date": rec["date"],
                "open": _num(rec["open"]),
                "high": _num(rec["high"]),
                "low": _num(rec["low"]),
                "close": _num(rec["close"]),
                "prev_close": _num(rec["prev_close"]),
                "volume": _num(rec["volume"]),
            }
    return out


def save_last_prices(table, path=LAST_PRICES_PATH):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        for symbol in sorted(table):
            row = table[symbol]
            writer.writerow({k: ("" if row.get(k) is None else row[k]) for k in FIELDS})


def latest_session(table):
    dates = [r["date"] for r in table.values()]
    return max(dates) if dates else None


def is_stale_duplicate(table, new_rows):
    """True if new_rows repeat the previous session's closes+volumes (upstream
    sometimes re-publishes the last file on closed days)."""
    prev = latest_session(table)
    if not prev or not new_rows:
        return False
    prev_rows = {s: r for s, r in table.items() if r["date"] == prev}
    common = [r for r in new_rows if r["symbol"] in prev_rows]
    if len(common) < 20:
        return False
    same = sum(
        1 for r in common
        if r["close"] == prev_rows[r["symbol"]]["close"]
        and r["volume"] == prev_rows[r["symbol"]]["volume"]
    )
    return same / len(common) >= STALE_DUP_THRESHOLD


def merge_day(table, rows):
    for r in rows:
        table[r["symbol"]] = r
    return table


# ---------------------------------------------------------------- sync
def dates_to_fetch(table, today):
    last = latest_session(table)
    if last:
        start = date.fromisoformat(last) + timedelta(days=1)
    else:
        start = today - timedelta(days=BOOTSTRAP_DAYS)
    start = max(start, today - timedelta(days=MAX_LOOKBACK_DAYS))
    days, d = [], start
    while d <= today:
        days.append(d)
        d += timedelta(days=1)
    return days


def sync_prices(table, today, fetcher=None):
    """Fetch every missing date up to `today`, oldest first.
    Returns (table, report) where report lists ingested / absent / error dates."""
    fetcher = fetcher or fetch_day
    report = {"ingested": [], "absent": [], "duplicate": [], "errors": []}
    for d in dates_to_fetch(table, today):
        text, status = fetcher(d)
        if status == "not_found":
            report["absent"].append(d.isoformat())
            continue
        if status != "ok":
            report["errors"].append(f"{d.isoformat()}: {status}")
            continue
        try:
            rows = parse_day(text, d)
        except ValueError as exc:
            report["errors"].append(f"{d.isoformat()}: {exc}")
            continue
        if not rows:
            report["absent"].append(d.isoformat())
            continue
        if is_stale_duplicate(table, rows):
            report["duplicate"].append(d.isoformat())
            continue
        merge_day(table, rows)
        report["ingested"].append(d.isoformat())
    return table, report


# ---------------------------------------------------------------- calendar
def load_holidays(path=os.path.join("config", "holidays.csv")):
    if not os.path.exists(path):
        return set()
    out = set()
    with open(path, newline="") as fh:
        for rec in csv.DictReader(fh):
            try:
                out.add(date.fromisoformat((rec.get("date") or "").strip()))
            except ValueError:
                continue
    return out


TRADING_WEEKDAYS = {0, 1, 2, 3, 4}  # Mon-Fri (NEPSE moved to Mon-Fri in 2026)


def missing_weekdays(latest_session_iso, today, holidays):
    """Trading weekdays after the latest stored session up to today (inclusive)
    for which we hold no data and that are not listed holidays."""
    if not latest_session_iso:
        return []
    d = date.fromisoformat(latest_session_iso) + timedelta(days=1)
    out = []
    while d <= today:
        if d.weekday() in TRADING_WEEKDAYS and d not in holidays:
            out.append(d)
        d += timedelta(days=1)
    return out
