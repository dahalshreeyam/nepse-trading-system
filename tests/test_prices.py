from datetime import date

from nepse_alerts import prices as px

CSV = ('S.No,Symbol,Open,High,Low,Close,Vol,Prev. Close\n'
       '1,AAA,100.00,110.00,95.00,105.00,"1,200.00",100.00\n'
       '2,BBB,50,50,50,50,0,50\n'
       '3,CCC,"1,010.00","1,020.00","1,000.00","1,015.50",300,"1,000.00"\n')


def test_parse_skips_untraded_and_handles_commas():
    rows = px.parse_day(CSV, date(2026, 12, 9))
    assert [r["symbol"] for r in rows] == ["AAA", "CCC"]
    assert rows[1]["close"] == 1015.5 and rows[1]["open"] == 1010.0
    assert rows[0]["volume"] == 1200.0 and rows[0]["date"] == "2026-12-09"


def test_sync_backfills_missing_days_and_skips_absent():
    files = {date(2026, 12, 8): CSV, date(2026, 12, 10): CSV.replace("105.00", "99.00")}
    table = {"AAA": {"symbol": "AAA", "date": "2026-12-07", "open": 1, "high": 1, "low": 1,
                     "close": 1, "prev_close": 1, "volume": 1}}

    def fetcher(d):
        return (files[d], "ok") if d in files else (None, "not_found")

    table, report = px.sync_prices(table, date(2026, 12, 10), fetcher)
    assert report["ingested"] == ["2026-12-08", "2026-12-10"]
    assert report["absent"] == ["2026-12-09"]
    assert table["AAA"]["date"] == "2026-12-10" and table["AAA"]["close"] == 99.0


def test_untraded_symbol_keeps_last_trade_row():
    table = {"ZZZ": {"symbol": "ZZZ", "date": "2026-12-01", "open": 5, "high": 5, "low": 5,
                     "close": 5, "prev_close": 5, "volume": 9}}
    table, _ = px.sync_prices(table, date(2026, 12, 2),
                              lambda d: (CSV, "ok") if d == date(2026, 12, 2) else (None, "not_found"))
    assert table["ZZZ"]["date"] == "2026-12-01"
    assert px.latest_session(table) == "2026-12-02"


def test_stale_duplicate_rejected():
    rows = [{"symbol": f"S{i}", "date": "2026-12-01", "open": 1, "high": 1, "low": 1,
             "close": 10 + i, "prev_close": 1, "volume": 100 + i} for i in range(40)]
    table = px.merge_day({}, rows)
    again = [dict(r, date="2026-12-02") for r in rows]
    assert px.is_stale_duplicate(table, again)
    changed = [dict(r, date="2026-12-02", close=r["close"] + 1) for r in rows]
    assert not px.is_stale_duplicate(table, changed)


def test_effective_today_before_noon_is_previous_day():
    from datetime import datetime
    assert px.effective_today(datetime(2026, 12, 10, 8, 51, tzinfo=px.NPT)) == date(2026, 12, 9)
    assert px.effective_today(datetime(2026, 12, 10, 18, 0, tzinfo=px.NPT)) == date(2026, 12, 10)


def test_missing_weekdays_respects_holidays_and_weekends():
    hol = {date(2026, 12, 8)}
    # last session Fri 4 Dec; today Wed 9 Dec -> Mon 7, (Tue 8 holiday), Wed 9
    got = px.missing_weekdays("2026-12-04", date(2026, 12, 9), hol)
    assert got == [date(2026, 12, 7), date(2026, 12, 9)]


def test_round_trip_csv(tmp_path):
    p = str(tmp_path / "lp.csv")
    t = px.merge_day({}, px.parse_day(CSV, date(2026, 12, 9)))
    px.save_last_prices(t, p)
    assert px.load_last_prices(p) == t
