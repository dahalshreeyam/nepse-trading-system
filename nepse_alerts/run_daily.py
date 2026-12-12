"""Daily orchestrator:  prices -> alerts -> Google Sheet.

Prints counts only. Never prints symbols, quantities or exit levels, because
GitHub Actions logs are public on a public repository."""
import os
import sys
from datetime import datetime, timezone

from . import alerts as al
from . import prices as px
from . import sheets as sh


def main():
    final_attempt = os.environ.get("FINAL_ATTEMPT", "false").lower() == "true"
    now = px.npt_now()
    now_str = now.strftime("%Y-%m-%d %H:%M")
    today = px.effective_today(now)
    started = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    table = px.load_last_prices()
    table, report = px.sync_prices(table, today)
    px.save_last_prices(table)
    latest = px.latest_session(table)
    print(f"Prices: ingested {len(report['ingested'])} day(s), "
          f"absent {len(report['absent'])}, duplicate {len(report['duplicate'])}, "
          f"errors {len(report['errors'])}; latest session {latest}; symbols {len(table)}")
    if not table:
        print("No price data at all - cannot continue.")
        return 1

    book = sh.connect()
    live_ws = sh.worksheet(book, sh.LIVE)
    alerts_ws = sh.worksheet(book, sh.ALERTS)
    system_ws = sh.worksheet(book, sh.SYSTEM)

    live_headers, live_rows = sh.read_table(live_ws)
    sh.require_headers(live_headers, ["Symbol", "Account", "Quantity", "WACC", "Exit Level"], sh.LIVE)
    alert_headers, alert_rows = sh.read_table(alerts_ws)
    sh.require_headers(alert_headers, al.ALERT_HEADERS, sh.ALERTS)
    sys_headers, sys_rows = sh.read_table(system_ws)
    sh.require_headers(sys_headers, al.SYSTEM_HEADERS, sh.SYSTEM)

    remind = sh.read_setting(book, sh.REMIND_LABEL, "YES").upper() != "NO"
    positions = al.parse_positions(live_rows)
    result = al.evaluate(positions, table, latest, alert_rows, remind, now_str)

    holidays = px.load_holidays()
    gaps = px.missing_weekdays(latest, today, holidays)
    messages = al.system_messages(positions, table, latest, today, gaps,
                                  final_attempt, sys_rows, now_str)

    sh.apply_updates(alerts_ws, alert_headers, result["updates"])
    sh.append_dict_rows(alerts_ws, alert_headers, result["new"])
    sh.append_dict_rows(system_ws, sys_headers, messages)
    sh.write_prices(sh.worksheet(book, sh.PRICES), table, latest)

    titles = [w.title for w in book.worksheets()]
    if sh.STATUS in titles:
        status_ws = book.worksheet(sh.STATUS)
        ok = not report["errors"]
        previous_success = ""
        for row in status_ws.get_all_values():
            if row and row[0].strip() == "Last Successful Run (UTC)" and len(row) > 1:
                previous_success = row[1]
        sh.write_status(status_ws, [
            ("Field", "Value"),
            ("Last Run Attempted (UTC)", started),
            ("Last Successful Run (UTC)", started if ok else previous_success),
            ("Target Date (NPT)", today.isoformat()),
            ("Attempt", "final" if final_attempt else "first"),
            ("Price Sync", "OK" if ok else "ERRORS: " + "; ".join(report["errors"][:3])),
            ("Latest Session In Data", latest or ""),
            ("Overall Status (last run)", "OK" if ok else "CHECK"),
            ("Positions Monitored", sum(1 for p in positions.values() if p["level"])),
            ("New Alerts This Run", len(result["new"])),
            ("Weekdays Without Data", len(gaps)),
        ])
    print(f"Positions {len(positions)}; new alerts {len(result['new'])}; "
          f"alert updates {len(result['updates'])}; system messages {len(messages)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
