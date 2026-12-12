# NEPSE exit alerts

Tells you when a stock you hold opens or closes at or below an exit level **you** set.
It does not generate entry signals and does not adjust prices.

## How it works
1. **GitHub Actions** (`.github/workflows/daily_pipeline.yml`) runs twice a day after the market closes.
   It downloads the day's NEPSE prices (unadjusted), fills in any days it missed, and keeps the latest
   traded row per symbol in `data/last_prices.csv`.
2. It reads **Live Positions** from your Google Sheet, compares the open and close with your **Exit Level**,
   and writes new rows to the **Alerts** tab. It also writes the **Prices** and **Status** tabs.
3. **Apps Script** (`apps_script/Code.gs`, `Setup.gs`) emails each new alert within ~15 minutes and gives you
   the menu to log sales, ignore alerts and remove stocks. All P/L maths lives in sheet formulas using the
   editable **Settings** tab (commission slabs, SEBON, DP, CGT).

## Sheet tabs
Live Positions (you edit columns A-G) | Alerts | Completed Trades | Summary | Settings | Prices | Status |
System Alerts | Exit Level Log | Archive

## Privacy
Positions and exit levels live only in the Google Sheet. The job's logs print counts, never symbols,
quantities or levels, because Actions logs are public on a public repository.

## Maintenance
* NEPSE holidays: list dates in `config/holidays.csv` (`date,note`) to silence "no data" notices.
* Tests: `pip install pytest openpyxl && python -m pytest tests` and `node tests/test_gs.js`.
  `python tests/formula_check.py` recalculates the sheet formulas in LibreOffice and compares them with the script.
* Secrets (Settings > Secrets > Actions): `GOOGLE_CREDENTIALS`, `SHEET_ID`.
