"""
The new piece: scrape the NEPSE Index's daily OHLC from sharesansar.com/market.

This page is NOT form-based (unlike index-history-data) - it's a plain page
that always shows the most recently completed session, same architecture as
today-share-price which the volunteer scraper has hit safely for 800+ days.

The page has an "Indices" table with columns:
    Index | Open | High | Low | Close | Point Change | % Change | Turnover
containing 4 rows (NEPSE Index, Sensitive Index, Float Index, Sensitive
Float Index), plus a "Sub Indices" table with the sector indices. We only
want the NEPSE Index row from the first ("Indices") table.

The page also shows an "As of <date>" label above the table - that's the
actual trading session date and should be used as the row's date, NOT
today's calendar date (same lesson as the stock-data lookahead/lag issue:
never assume the scrape date equals the session date).

NOTE: this script is untested against the live site from this environment
(sharesansar.com isn't reachable from this sandbox's network). It needs a
real test run - either you running it once locally/Colab, or a dry-run
GitHub Actions job - before we trust it in production.
"""

import requests
import pandas as pd
import re
from datetime import datetime, timedelta, timezone
from io import StringIO

NPT = timezone(timedelta(hours=5, minutes=45))
MARKET_URL = "https://www.sharesansar.com/market"

HEADERS = {
    # Plain, honest identification - no need to disguise since the site
    # has shown no bot-wall behavior anywhere we've tested.
    "User-Agent": "Mozilla/5.0 (compatible; nepse-trading-system/1.0)"
}


def fetch_nepse_index(timeout=15):
    """
    Returns a dict: {date, open, high, low, close, point_change, pct_change}
    for the NEPSE Index row, or raises with a clear error if the page
    structure doesn't match what we expect (fail loud, not silent).
    """
    resp = requests.get(MARKET_URL, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    html = resp.text

    # Find the "As of <date>" text that immediately precedes the Indices
    # table, so we tag the row with the correct trading session date
    # rather than assuming it's today.
    as_of_match = re.search(r"As of\s*<span[^>]*>\s*(\d{4}-\d{2}-\d{2})\s*</span>", html)
    if not as_of_match:
        raise ValueError(
            "Could not find an 'As of <date>' marker on the page - "
            "site layout may have changed."
        )
    session_date = as_of_match.group(1)

    # Parse all tables on the page; find the one with the Indices columns.
    tables = pd.read_html(StringIO(html))
    indices_table = None
    for t in tables:
        cols = [str(c).strip() for c in t.columns]
        if "Index" in cols and "Close" in cols and "Open" in cols:
            indices_table = t
            break

    if indices_table is None:
        raise ValueError(
            "Could not locate the Indices table on the page - "
            "site layout may have changed."
        )

    row = indices_table[indices_table["Index"].astype(str).str.strip() == "NEPSE Index"]
    if row.empty:
        raise ValueError("Indices table found, but no 'NEPSE Index' row in it.")

    row = row.iloc[0]

    def clean_num(x):
        return float(str(x).replace(",", ""))

    return {
        "date": session_date,
        "open": clean_num(row["Open"]),
        "high": clean_num(row["High"]),
        "low": clean_num(row["Low"]),
        "close": clean_num(row["Close"]),
        "point_change": clean_num(row.get("Point Change", "0")),
        "pct_change": clean_num(str(row.get("% Change", "0")).replace("%", "")),
    }


if __name__ == "__main__":
    result = fetch_nepse_index()
    print(result)
