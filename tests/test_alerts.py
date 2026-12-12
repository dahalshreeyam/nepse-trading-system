from nepse_alerts import alerts as al

PRICES = {
    "AAA": {"symbol": "AAA", "date": "2026-12-09", "open": 100.0, "high": 101.0, "low": 94.0,
            "close": 95.0, "prev_close": 100.0, "volume": 1},
    "BBB": {"symbol": "BBB", "date": "2026-12-09", "open": 98.0, "high": 120.0, "low": 97.0,
            "close": 118.0, "prev_close": 100.0, "volume": 1},
}


def pos(rows):
    return al.parse_positions(rows)


def live(sym, level, acct="Positional", qty=10, wacc=110):
    return {"Symbol": sym, "Account": acct, "Quantity": qty, "WACC": wacc, "Exit Level": level}


def test_close_trigger_creates_pending_alert():
    out = al.evaluate(pos([live("AAA", 96)]), PRICES, "2026-12-09", [], True, "now")
    assert len(out["new"]) == 1
    a = out["new"][0]
    assert a["Trigger"] == "Close at/below level" and a["Action"] == "Pending"
    assert a["Day Change"] == -0.05 and a["Vs Level"] == round(95 / 96 - 1, 4)


def test_open_only_trigger():
    # open 98 <= 98.5 but close 118 > 98.5
    out = al.evaluate(pos([live("BBB", 98.5)]), PRICES, "2026-12-09", [], True, "now")
    assert out["new"][0]["Trigger"] == "Open at/below level"


def test_no_alert_when_above_level_or_no_level_or_no_price():
    out = al.evaluate(pos([live("AAA", 90), live("BBB", ""), live("CCC", 5)]),
                      PRICES, "2026-12-09", [], True, "now")
    assert out["new"] == []


def existing(action, level=96, session="2026-12-08", sym="AAA"):
    return {"_row": 2, "Alert ID": "x", "Symbol": sym, "Account": "Positional",
            "Exit Level": str(level), "Action": action, "Session Date": session}


def test_pending_not_duplicated_and_reminds_on_newer_session():
    out = al.evaluate(pos([live("AAA", 96)]), PRICES, "2026-12-09", [existing("Pending")], True, "now")
    assert out["new"] == []
    assert out["updates"][0][1]["Type"] == "REMINDER" and out["updates"][0][1]["Email Sent"] == ""


def test_no_reminder_same_session_or_when_disabled():
    same = al.evaluate(pos([live("AAA", 96)]), PRICES, "2026-12-09",
                       [existing("Pending", session="2026-12-09")], True, "now")
    off = al.evaluate(pos([live("AAA", 96)]), PRICES, "2026-12-09", [existing("Pending")], False, "now")
    assert same["updates"] == [] and off["updates"] == []


def test_ignored_stays_quiet_then_rearms_on_recovery():
    quiet = al.evaluate(pos([live("AAA", 96)]), PRICES, "2026-12-09", [existing("Ignored")], True, "now")
    assert quiet["new"] == [] and quiet["updates"] == []
    recovered = dict(PRICES, AAA=dict(PRICES["AAA"], open=120.0, close=125.0))
    rearm = al.evaluate(pos([live("AAA", 96)]), recovered, "2026-12-09", [existing("Ignored")], True, "now")
    assert rearm["updates"][0][1]["Action"] == "Re-armed" and rearm["new"] == []


def test_new_level_after_ignore_alerts_again():
    out = al.evaluate(pos([live("AAA", 97)]), PRICES, "2026-12-09", [existing("Ignored", level=96)], True, "now")
    assert len(out["new"]) == 1 and out["new"][0]["Exit Level"] == 97


def test_pending_cleared_superseded_or_position_gone():
    recovered = dict(PRICES, AAA=dict(PRICES["AAA"], open=120.0, close=125.0))
    cleared = al.evaluate(pos([live("AAA", 96)]), recovered, "2026-12-09", [existing("Pending")], True, "now")
    assert cleared["updates"][0][1]["Action"] == "Auto-cleared"
    sup = al.evaluate(pos([live("AAA", 90)]), PRICES, "2026-12-09", [existing("Pending")], True, "now")
    assert sup["updates"][0][1]["Action"] == "Superseded"
    gone = al.evaluate(pos([]), PRICES, "2026-12-09", [existing("Pending")], True, "now")
    assert gone["updates"][0][1]["Action"] == "Auto-cleared"


def test_same_symbol_two_accounts_alert_separately():
    out = al.evaluate(pos([live("AAA", 96, "Positional"), live("AAA", 96, "Long-term")]),
                      PRICES, "2026-12-09", [], True, "now")
    assert len(out["new"]) == 2
    assert len({a["Alert ID"] for a in out["new"]}) == 2


def test_no_trade_latest_session_noted():
    stale = dict(PRICES, AAA=dict(PRICES["AAA"], date="2026-12-07"))
    out = al.evaluate(pos([live("AAA", 96)]), stale, "2026-12-09", [], True, "now")
    assert "No trade in latest session" in out["new"][0]["Note"]


def test_system_messages_dedupe_and_stale_only_on_final():
    from datetime import date
    p = pos([live("ZZZ", 50)])
    msgs = al.system_messages(p, PRICES, "2026-12-04", date(2026, 12, 9),
                              [date(2026, 12, 7), date(2026, 12, 9)], True, [], "2026-12-09 22:45")
    kinds = {m["Type"] for m in msgs}
    assert kinds == {"NO_PRICE", "STALE_DATA"}
    again = al.system_messages(p, PRICES, "2026-12-04", date(2026, 12, 9),
                               [date(2026, 12, 7), date(2026, 12, 9)], True, msgs, "later")
    assert again == []
    first_attempt = al.system_messages(pos([]), PRICES, "2026-12-04", date(2026, 12, 9),
                                       [date(2026, 12, 7), date(2026, 12, 9)], False, [], "x")
    assert first_attempt == []
