const run = require('./gs_harness');
const assert = require('assert');
const settings = { commMin: 10, sebonPct: 0.00015, dpBuy: 0, dpSell: 25, cgtShort: 0.05, cgtLong: 0.0375, cgtDays: 365,
  buyIncluded: false, slabFrom: [0, 50000.01, 500000.01, 2000000.01, 10000000.01], slabRate: [0.0036, 0.0033, 0.0031, 0.0027, 0.0024] };
global.S = settings;
const calc = (p, s) => run(`tsCalcSale_(${JSON.stringify(p).replace(/"(buyDate|sellDate)":"([^"]*)"/g, '"$1":new Date("$2")')}, ${JSON.stringify(s)})`);

// ShareHub worked example: buy 1000 @ 450 (no buy DP), sell @ 560 -> sell charges 1,845.00, CGT 5,330.13 (5%)
let r = calc({ qty: 1000, wacc: 450, exitPrice: 560, buyDate: '2026-11-01T00:00:00', sellDate: '2026-12-09T00:00:00' }, settings);
assert.strictEqual(r.buyCharges, 1552.5);
assert.strictEqual(r.sellCharges, 1845);
assert(Math.abs(r.cgt - 5330.13) <= 0.01, 'cgt ' + r.cgt);
assert(Math.abs(r.net - 101272.37) <= 0.02, 'net ' + r.net);
assert.strictEqual(r.gross, 110000);

// small trade: 100 @ 500 buy with DP 25 -> 180 + 7.5 + 25 = 212.5 ; minimum commission rule
const s2 = Object.assign({}, settings, { dpBuy: 25 });
r = calc({ qty: 100, wacc: 500, exitPrice: 500, buyDate: null, sellDate: '2026-12-09T00:00:00' }, s2);
assert.strictEqual(r.buyCharges, 212.5);
r = calc({ qty: 10, wacc: 100, exitPrice: 100, buyDate: null, sellDate: '2026-12-09T00:00:00' }, s2);
assert.strictEqual(r.buyCharges, 10 + 0.15 + 25);       // 1,000 trade -> Rs 10 minimum commission

// long-term rate when held more than 365 days, loss pays no CGT, buy charges already included
r = calc({ qty: 100, wacc: 100, exitPrice: 150, buyDate: '2025-01-01T00:00:00', sellDate: '2026-12-09T00:00:00' }, settings);
assert.strictEqual(r.cgtRate, 0.0375);
r = calc({ qty: 100, wacc: 100, exitPrice: 80, buyDate: '2026-11-01T00:00:00', sellDate: '2026-12-09T00:00:00' }, settings);
assert.strictEqual(r.cgt, 0); assert(r.net < 0);
r = calc({ qty: 100, wacc: 100, exitPrice: 100, buyDate: null, sellDate: '2026-12-09T00:00:00' }, Object.assign({}, settings, { buyIncluded: true }));
assert.strictEqual(r.buyCharges, 0);

// slab boundaries: exactly 50,000 uses 0.36 %; 50,000.01 uses 0.33 %
assert.strictEqual(run(`tsCharges_(50000, 0, ${JSON.stringify(settings)})`), 180 + 7.5);
assert(Math.abs(run(`tsCharges_(50000.01, 0, ${JSON.stringify(settings)})`) - (50000.01 * 0.0033 + 50000.01 * 0.00015)) < 1e-9);

// parsing helpers
assert.strictEqual(run('tsParseNumber_("1,250.50")'), 1250.5);
assert.strictEqual(run('tsParseNumber_("abc")'), null);
assert.strictEqual(run('tsParseDate_("2026-02-30")'), null);

// schema parity with the Python side
const py = JSON.parse(require('child_process').execSync(
  'python3 -c "import json;from nepse_alerts import alerts as a;print(json.dumps([a.ALERT_HEADERS,a.SYSTEM_HEADERS]))"',
  { cwd: require('path').join(__dirname, '..') }).toString());
assert.strictEqual(JSON.stringify(run('TS_ALERT_HEADERS')), JSON.stringify(py[0]));
assert.strictEqual(JSON.stringify(run('TS_SYSTEM_HEADERS')), JSON.stringify(py[1]));
assert.strictEqual(run('TS_SETTINGS.filter(function(s){return s.name==="REMIND_PENDING"})[0].label'),
  require('child_process').execSync('python3 -c "from nepse_alerts import sheets;print(sheets.REMIND_LABEL,end=\'\')"', { cwd: require('path').join(__dirname, '..') }).toString());
const priceHdr = run('TS_PRICES.map(function(c){return c.h})');
assert.strictEqual(JSON.stringify(priceHdr), JSON.stringify(JSON.parse(require('child_process').execSync('python3 -c "import json;from nepse_alerts import sheets;print(json.dumps(sheets.PRICE_HEADERS))"', { cwd: require('path').join(__dirname, '..') }))));
console.log('all JS tests passed');
