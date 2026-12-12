"""Recalculate the Live Positions formulas in LibreOffice and compare with the JS calculator.
Run:  python3 tests/formula_check.py   (needs LibreOffice + openpyxl + node)"""
import json, os, subprocess, sys, tempfile, shutil
from datetime import date, timedelta
from openpyxl import Workbook, load_workbook
from openpyxl.workbook.defined_name import DefinedName

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = r'''
const run = require("%s/tests/gs_harness");
const headers = JSON.parse(JSON.stringify(run("TS_LIVE.map(function(c){return {h:c.h,input:!!c.input}})")));
const rows = {};
for (const r of [2,3,4,5,6,7,8]) rows[r] = JSON.parse(JSON.stringify(run("tsLiveFormulas_(" + r + ")")));
console.log(JSON.stringify({headers, rows}));
''' % ROOT
schema = json.loads(subprocess.check_output(["node", "-e", NODE]))
H = [c["h"] for c in schema["headers"]]
calc_cols = [c["h"] for c in schema["headers"] if not c["input"]]
today = date.today()

wb = Workbook()
live = wb.active; live.title = "Live Positions"
settings = wb.create_sheet("Settings"); prices = wb.create_sheet("Prices"); alerts = wb.create_sheet("Alerts")
vals = {"COMM_MIN": 10, "SEBON_PCT": 0.00015, "DP_BUY": 0, "DP_SELL": 25, "CGT_SHORT": 0.05, "CGT_LONG": 0.0375,
        "CGT_DAYS": 365, "BUY_CHARGES_INCLUDED": "NO"}
for i, (k, v) in enumerate(vals.items(), start=1):
    settings.cell(i, 1, k); settings.cell(i, 2, v)
    wb.defined_names[k] = DefinedName(k, attr_text=f"Settings!$B${i}")
slabs = [(0, .0036), (50000.01, .0033), (500000.01, .0031), (2000000.01, .0027), (10000000.01, .0024)]
for i, (a, b) in enumerate(slabs, start=20):
    settings.cell(i, 1, a); settings.cell(i, 2, b)
wb.defined_names["SLAB_FROM"] = DefinedName("SLAB_FROM", attr_text="Settings!$A$20:$A$24")
wb.defined_names["SLAB_RATE"] = DefinedName("SLAB_RATE", attr_text="Settings!$B$20:$B$24")

prices.append(["Symbol", "Last Trade Date", "Open", "High", "Low", "Close", "Prev Close", "Volume", "Traded Latest Session"])
prices.append(["AAA", "2026-12-09", 555, 565, 550, 560, 540, 1000, "YES"])
prices.append(["BBB", "2026-12-09", 148, 152, 147, 150, 149, 1000, "YES"])
prices.append(["CCC", "2026-12-09", 195, 196, 188, 190, 200, 1000, "YES"])
prices.append(["FFF", "2026-12-04", 100, 100, 100, 100, 99, 1000, "NO"])
alerts.append(["Alert ID", "Created", "Session Date", "Symbol", "Account", "Quantity", "WACC", "Exit Level", "Open", "Close", "Low",
               "Day Change", "Vs Level", "Trigger", "Type", "Action", "Resolved On", "Email Sent", "Note"])
alerts.append(["x", "", "", "CCC", "Positional", 50, 200, 195, "", "", "", "", "", "", "NEW", "Ignored", "", "", ""])

live.append(H)
d = lambda n: today - timedelta(days=n)
inputs = {
    2: ["AAA", "Positional", 1000, 450, d(100), 500, ""],     # profit, short-term
    3: ["BBB", "Long-term", 100, 100, d(400), 120, ""],       # profit, long-term CGT
    4: ["CCC", "Positional", 50, 200, d(30), 195, ""],        # open 195 <= level 195 -> below level, ignored alert
    5: ["DDD", "Positional", 10, 100, d(5), 90, ""],          # no price
    6: ["EEE", "Positional", 10, 100, d(5), None, ""],        # no price (checked first) - level blank
    7: ["FFF", "Positional", 10, 100, d(5), 90, ""],          # last traded earlier
}
for r, row in inputs.items():
    for c, v in enumerate(row, start=1):
        if v is not None:
            live.cell(r, c, v)
    for h, f in zip(calc_cols, schema["rows"][str(r)]):
        live.cell(r, H.index(h) + 1, f)

tmp = tempfile.mkdtemp()
src = os.path.join(tmp, "t.xlsx"); wb.save(src)
subprocess.run(["soffice", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", os.path.join(tmp, "out"), src],
               check=True, capture_output=True, timeout=180)
res = load_workbook(os.path.join(tmp, "out", "t.xlsx"), data_only=True)["Live Positions"]
get = lambda r, h: res.cell(r, H.index(h) + 1).value

# expected via the JS calculator (same inputs, same settings, today as sell date)
def js(qty, wacc, price, bought):
    code = (f'const run=require("{ROOT}/tests/gs_harness");'
            f'const s={{commMin:10,sebonPct:0.00015,dpBuy:0,dpSell:25,cgtShort:0.05,cgtLong:0.0375,cgtDays:365,buyIncluded:false,'
            f'slabFrom:[0,50000.01,500000.01,2000000.01,10000000.01],slabRate:[0.0036,0.0033,0.0031,0.0027,0.0024]}};'
            f'const t=new Date();const td=new Date(t.getFullYear(),t.getMonth(),t.getDate());'
            f'const b=new Date(td.getTime()-{bought}*86400000);'
            f'global.s=s;console.log(JSON.stringify(run("tsCalcSale_({{qty:{qty},wacc:{wacc},exitPrice:{price},buyDate:new Date(" + b.getTime() + "),sellDate:new Date(" + td.getTime() + ")}}, " + JSON.stringify(s) + ")")));')
    return json.loads(subprocess.check_output(["node", "-e", code]))

ok = True
def check(label, got, exp, tol=0.011):
    global ok
    good = got is not None and abs(float(got) - float(exp)) <= tol
    ok &= good
    print(("PASS " if good else "FAIL ") + f"{label}: sheet={got} js={exp}")

for r, qty, wacc, price, bought in [(2, 1000, 450, 560, 100), (3, 100, 100, 150, 400), (4, 50, 200, 190, 30)]:
    e = js(qty, wacc, price, bought)
    check(f"row{r} buy charges", get(r, "Buy Charges (Rs)"), e["buyCharges"])
    check(f"row{r} sell charges", get(r, "Sell Charges (Rs)"), e["sellCharges"])
    check(f"row{r} CGT", get(r, "CGT (Rs)"), e["cgt"])
    check(f"row{r} gross P/L", get(r, "Gross P/L (Rs)"), e["gross"])
    check(f"row{r} net P/L", get(r, "Net P/L (Rs)"), e["net"])
    check(f"row{r} days held", get(r, "Days Held"), bought, 0)

check("row2 day P/L ((560-540)*1000)", get(2, "Day P/L (Rs)"), 20000)
check("row2 vs exit level (560-500)/500", get(2, "Vs Exit Level"), 0.12, 1e-9)
for r, want in [(2, "OK"), (3, "OK"), (4, "BELOW LEVEL (ignored)"), (5, "NO PRICE"), (6, "NO PRICE"), (7, "OK (no trade today)")]:
    got = get(r, "Status"); good = got == want; ok &= good
    print(("PASS " if good else "FAIL ") + f"row{r} status: {got!r} (want {want!r})")
check("row7 day P/L (not traded latest -> 0)", get(7, "Day P/L (Rs)"), 0)
shutil.rmtree(tmp, ignore_errors=True)
print("ALL FORMULA CHECKS PASSED" if ok else "SOME CHECKS FAILED")
sys.exit(0 if ok else 1)
