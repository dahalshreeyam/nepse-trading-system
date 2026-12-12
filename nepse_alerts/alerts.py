"""Pure alert logic (no network, no Google Sheets) so it can be unit-tested.

An alert fires when, for the most recent traded row of a held symbol, the OPEN
or the CLOSE is at or below the exit level typed in the sheet.

Alert life-cycle (column "Action" in the Alerts tab):
  Pending       alerted, waiting for the user
  Ignored       user dismissed it (stays quiet until the exit level changes
                or the price recovers above the level)
  Executed      user logged the sale (same quiet rule as Ignored)
  Re-armed      Ignored/Executed alert whose price recovered -> may alert again
  Auto-cleared  Pending alert that no longer applies (price recovered, or the
                position is gone)
  Superseded    Pending alert whose exit level the user has since changed
"""
from datetime import timedelta

ALERT_HEADERS = [
    "Alert ID", "Created", "Session Date", "Symbol", "Account", "Quantity", "WACC",
    "Exit Level", "Open", "Close", "Low", "Day Change", "Vs Level", "Trigger",
    "Type", "Action", "Resolved On", "Email Sent", "Note",
]
SYSTEM_HEADERS = ["Created", "Key", "Type", "Message", "Email Sent"]

ACTIVE = {"Pending", "Ignored", "Executed"}
STALE_AFTER_WEEKDAYS = 2
SYSTEM_DEDUPE_DAYS = 7


def _norm_symbol(value):
    return str(value or "").strip().upper()


def _norm_account(value):
    return str(value or "").strip()


def _num(value):
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


def key_of(symbol, account, level):
    return (_norm_symbol(symbol), _norm_account(account).lower(), round(float(level), 2))


def trigger_text(price, level):
    open_hit = price["open"] is not None and price["open"] <= level
    close_hit = price["close"] is not None and price["close"] <= level
    if open_hit and close_hit:
        return "Open and Close at/below level"
    if open_hit:
        return "Open at/below level"
    if close_hit:
        return "Close at/below level"
    return ""


def is_triggered(price, level):
    return bool(trigger_text(price, level))


def parse_positions(rows):
    """rows: list of dicts keyed by Live Positions headers. Keeps one entry per
    (symbol, account); rows without a symbol are ignored."""
    out = {}
    for rec in rows:
        symbol = _norm_symbol(rec.get("Symbol"))
        if not symbol:
            continue
        account = _norm_account(rec.get("Account"))
        level = _num(rec.get("Exit Level"))
        out[(symbol, account.lower())] = {
            "symbol": symbol,
            "account": account,
            "qty": _num(rec.get("Quantity")),
            "wacc": _num(rec.get("WACC")),
            "level": level if level and level > 0 else None,
        }
    return out


def _snapshot(price, level):
    prev = price.get("prev_close")
    return {
        "Session Date": price["date"],
        "Open": price["open"],
        "Close": price["close"],
        "Low": price["low"],
        "Day Change": round(price["close"] / prev - 1, 4) if prev else "",
        "Vs Level": round(price["close"] / level - 1, 4),
        "Trigger": trigger_text(price, level),
    }


def evaluate(positions, prices, latest_session, alerts, remind, now_str):
    """Decide what to write to the Alerts tab.

    positions: output of parse_positions
    prices:    {symbol: row} from last_prices
    alerts:    existing Alerts rows as dicts (with '_row' = sheet row number)
    Returns {'new': [row dicts], 'updates': [(sheet_row, {col: value})]}"""
    updates = []
    active_keys = set()

    for al in alerts:
        action = (al.get("Action") or "").strip() or "Pending"
        if action not in ACTIVE:
            continue
        symbol = _norm_symbol(al.get("Symbol"))
        account = _norm_account(al.get("Account"))
        a_level = _num(al.get("Exit Level"))
        if not symbol or a_level is None:
            continue
        pos = positions.get((symbol, account.lower()))
        row = al["_row"]

        if pos is None:
            if action == "Pending":
                updates.append((row, {"Action": "Auto-cleared", "Resolved On": now_str,
                                      "Note": "Position no longer in Live Positions"}))
            continue
        if pos["level"] is None or round(pos["level"], 2) != round(a_level, 2):
            if action == "Pending":
                updates.append((row, {"Action": "Superseded", "Resolved On": now_str,
                                      "Note": "Exit level was changed"}))
            continue

        price = prices.get(symbol)
        if price is None:
            active_keys.add(key_of(symbol, account, a_level))
            continue
        triggered = is_triggered(price, a_level)

        if action == "Pending":
            if not triggered:
                updates.append((row, {"Action": "Auto-cleared", "Resolved On": now_str,
                                      "Note": "Price recovered above exit level"}))
                continue
            active_keys.add(key_of(symbol, account, a_level))
            if remind and price["date"] > (al.get("Session Date") or ""):
                change = _snapshot(price, a_level)
                change.update({"Type": "REMINDER", "Email Sent": "",
                               "Note": "Reminder: still at/below exit level, no action logged yet"})
                updates.append((row, change))
        else:  # Ignored / Executed
            if triggered:
                active_keys.add(key_of(symbol, account, a_level))
            else:
                updates.append((row, {"Action": "Re-armed", "Resolved On": now_str,
                                      "Note": "Price recovered above exit level; alert re-armed"}))

    existing_ids = {str(a.get("Alert ID") or "") for a in alerts}
    new = []
    for (symbol, acct_l), pos in positions.items():
        level = pos["level"]
        price = prices.get(symbol)
        if level is None or price is None or not is_triggered(price, level):
            continue
        if key_of(symbol, pos["account"], level) in active_keys:
            continue
        base = f"{price['date'].replace('-', '')}-{symbol}-{pos['account'].replace(' ', '') or 'NA'}"
        alert_id, n = base, 1
        while alert_id in existing_ids:
            n += 1
            alert_id = f"{base}-{n}"
        existing_ids.add(alert_id)
        note = ""
        if price["date"] < (latest_session or ""):
            note = f"No trade in latest session; using last trade on {price['date']}"
        row = {
            "Alert ID": alert_id, "Created": now_str, "Symbol": symbol,
            "Account": pos["account"], "Quantity": pos["qty"] if pos["qty"] is not None else "",
            "WACC": pos["wacc"] if pos["wacc"] is not None else "",
            "Exit Level": level, "Type": "NEW", "Action": "Pending",
            "Resolved On": "", "Email Sent": "", "Note": note,
        }
        row.update(_snapshot(price, level))
        new.append(row)
    return {"new": new, "updates": updates}


def system_messages(positions, prices, latest_session, today, missing_days,
                    final_attempt, existing, now_str):
    """Messages about data problems. `existing` = rows of the System Alerts tab."""
    cutoff = (today - timedelta(days=SYSTEM_DEDUPE_DAYS)).isoformat()
    recent = {(r.get("Key") or "") for r in existing if (r.get("Created") or "")[:10] >= cutoff}
    out = []

    def add(key, kind, message):
        if key not in recent:
            out.append({"Created": now_str, "Key": key, "Type": kind,
                        "Message": message, "Email Sent": ""})
            recent.add(key)

    for (symbol, _), pos in positions.items():
        if pos["level"] is not None and symbol not in prices:
            add(f"NOPRICE|{symbol}", "NO_PRICE",
                f"{symbol} has an exit level but no price was found for it in the last "
                f"45 days. Check the symbol spelling, or the stock may be suspended/illiquid. "
                f"It is NOT being monitored.")
    if final_attempt and len(missing_days) >= STALE_AFTER_WEEKDAYS:
        add(f"STALE|{today.isoformat()}", "STALE_DATA",
            f"No new NEPSE price data for {len(missing_days)} weekdays "
            f"(last session stored: {latest_session}). If NEPSE was closed for a holiday, "
            f"ignore this or add the dates to config/holidays.csv. Otherwise the data "
            f"pipeline needs attention - exit levels are NOT being checked.")
    return out
