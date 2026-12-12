"""End-to-end run of the daily job against an in-memory fake Google Sheet."""
import gspread
import pytest

from nepse_alerts import alerts as al
from nepse_alerts import prices as px
from nepse_alerts import run_daily
from nepse_alerts import sheets as sh

LIVE_HEADERS = ["Symbol", "Account", "Quantity", "WACC", "Buy Date", "Exit Level", "Notes", "Status"]
DAY = ('S.No,Symbol,Open,High,Low,Close,Vol,Prev. Close\n'
       + "".join(f"{i},S{i:02d},100,101,99,{100+i},{500+i},100\n" for i in range(40))
       + '41,GBIME,250,251,238,240,5000,255\n42,NABIL,900,910,890,905,100,900\n')


class FakeWS:
    def __init__(self, title, rows):
        self.title, self.grid = title, [list(map(str, r)) for r in rows]

    def get_all_values(self):
        return [list(r) for r in self.grid]

    def append_rows(self, rows, value_input_option="RAW"):
        self.grid += [[("" if v is None else str(v)) for v in r] for r in rows]

    def batch_update(self, data, raw=True):
        for item in data:
            col, row = gspread.utils.a1_to_rowcol(item["range"])[1], gspread.utils.a1_to_rowcol(item["range"])[0]
            while len(self.grid) < row:
                self.grid.append([])
            r = self.grid[row - 1]
            while len(r) < col:
                r.append("")
            r[col - 1] = str(item["values"][0][0])

    def clear(self):
        self.grid = []

    def update(self, values, range_name=None, raw=True):
        self.grid = [[str(c) for c in r] for r in values]


class FakeBook:
    def __init__(self, sheets):
        self.sheets = {s.title: s for s in sheets}

    def worksheet(self, title):
        if title not in self.sheets:
            raise gspread.WorksheetNotFound(title)
        return self.sheets[title]

    def worksheets(self):
        return list(self.sheets.values())


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    live = FakeWS(sh.LIVE, [LIVE_HEADERS,
                            ["GBIME", "Positional", "100", "255", "2026-07-06", "245", "", ""],
                            ["NABIL", "Long-term", "50", "800", "2025-01-01", "850", ""],
                            ["NOPE", "Positional", "10", "100", "", "90", ""]])
    alerts = FakeWS(sh.ALERTS, [al.ALERT_HEADERS])
    system = FakeWS(sh.SYSTEM, [al.SYSTEM_HEADERS])
    settings = FakeWS(sh.SETTINGS, [["Setting", "Value"], [sh.REMIND_LABEL, "YES"]])
    book = FakeBook([live, alerts, system, settings, FakeWS(sh.PRICES, []), FakeWS(sh.STATUS, [])])
    monkeypatch.setattr(sh, "connect", lambda: book)
    monkeypatch.setattr(px, "fetch_day",
                        lambda d, timeout=30: (DAY, "ok") if d.isoformat() == "2026-12-09" else (None, "not_found"))
    monkeypatch.setattr(px, "effective_today", lambda now=None: __import__("datetime").date(2026, 12, 9))
    monkeypatch.setenv("FINAL_ATTEMPT", "true")
    return book


def test_full_run_creates_alert_system_notice_prices_and_status(env, capsys):
    assert run_daily.main() == 0
    alerts = env.sheets[sh.ALERTS].grid
    body = alerts[1:]
    assert len(body) == 1
    row = dict(zip(alerts[0], body[0]))
    assert row["Symbol"] == "GBIME" and row["Action"] == "Pending" and row["Type"] == "NEW"
    assert row["Trigger"] == "Close at/below level" and row["Email Sent"] == ""
    sys_rows = env.sheets[sh.SYSTEM].grid[1:]
    assert len(sys_rows) == 1 and "NOPE" in sys_rows[0][3]
    prices = env.sheets[sh.PRICES].grid
    assert prices[0] == sh.PRICE_HEADERS and any(r[0] == "GBIME" and r[-1] == "YES" for r in prices)
    status = dict((r[0], r[1]) for r in env.sheets[sh.STATUS].grid)
    assert status["Latest Session In Data"] == "2026-12-09" and status["New Alerts This Run"] == "1"
    out = capsys.readouterr().out
    assert "GBIME" not in out and "NABIL" not in out and "245" not in out   # nothing private in public logs


def test_second_run_same_day_is_idempotent(env):
    run_daily.main()
    before = [list(r) for r in env.sheets[sh.ALERTS].grid]
    sys_before = len(env.sheets[sh.SYSTEM].grid)
    run_daily.main()
    assert env.sheets[sh.ALERTS].grid == before
    assert len(env.sheets[sh.SYSTEM].grid) == sys_before


def test_ignore_then_level_change_flow(env):
    run_daily.main()
    ws = env.sheets[sh.ALERTS]
    ws.grid[1][ws.grid[0].index("Action")] = "Ignored"
    run_daily.main()
    assert len(ws.grid) == 2                                   # still quiet
    live = env.sheets[sh.LIVE]
    live.grid[1][5] = "250"                                    # user raises the exit level
    run_daily.main()
    assert len(ws.grid) == 3 and ws.grid[2][ws.grid[0].index("Exit Level")] == "250.0"


def test_missing_tab_gives_clear_error(env):
    del env.sheets[sh.ALERTS]
    with pytest.raises(sh.SheetSetupError):
        run_daily.main()
