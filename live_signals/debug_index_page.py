import requests

MARKET_URL = "https://www.sharesansar.com/market"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; nepse-trading-system/1.0)"}

resp = requests.get(MARKET_URL, headers=HEADERS, timeout=15)
print("STATUS:", resp.status_code)
html = resp.text
print("HTML LENGTH:", len(html))

# Does "As of" appear anywhere at all?
idx = html.find("As of")
print("\n'As of' found at index:", idx)
if idx != -1:
    print("Context around it:")
    print(repr(html[idx-50:idx+150]))
else:
    # try lowercase / variations
    for variant in ["as of", "As On", "as on", "Updated"]:
        idx2 = html.lower().find(variant.lower())
        print(f"'{variant}' found at:", idx2)
        if idx2 != -1:
            print("  context:", repr(html[idx2-50:idx2+150]))

# Show first 1500 chars so we can see general structure
print("\n--- FIRST 1500 CHARS ---")
print(html[:1500])

# Try pandas table parsing regardless, see what tables exist
import pandas as pd
from io import StringIO
try:
    tables = pd.read_html(StringIO(html))
    print(f"\n--- {len(tables)} TABLES FOUND ---")
    for i, t in enumerate(tables):
        print(f"Table {i}: columns={list(t.columns)}, shape={t.shape}")
except Exception as e:
    print("read_html failed:", e)
