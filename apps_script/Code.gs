/**
 * NEPSE Exit Alerts - Code.gs
 * ---------------------------------------------------------------------------
 * Menu actions, sale logging, e-mail alerts and small automatic helpers.
 * Works together with Setup.gs. These two files REPLACE all old script files
 * (delete the old Code, SheetFormatting and Dashboard files first).
 *
 * What runs by itself:
 *   - onEdit            : capitalises symbols, logs every Exit Level change
 *   - sendPendingEmails : time trigger (every 15 min) - emails new alerts
 */

const TS_TZ = 'Asia/Kathmandu';

// ===========================================================================
// Menu
// ===========================================================================
function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('Trading System')
    .addItem('Log sale for selected position', 'logSaleForSelectedPosition')
    .addSeparator()
    .addItem('Alert: mark executed (log the sale)', 'alertMarkExecuted')
    .addItem('Alert: ignore this time', 'alertIgnore')
    .addSeparator()
    .addItem('Remove selected position (no sale)', 'removeSelectedPosition')
    .addSeparator()
    .addItem('Set up / repair sheets', 'setupSheets')
    .addItem('Install email trigger', 'installTriggers')
    .addItem('Send test email', 'sendTestEmail')
    .addToUi();
}

// ===========================================================================
// Pure helpers (also unit-tested outside Google)
// ===========================================================================
function tsParseNumber_(text) {
  const t = String(text === null || text === undefined ? '' : text).replace(/[,\s]/g, '');
  if (t === '') { return null; }
  const n = Number(t);
  return isFinite(n) ? n : null;
}

function tsDayNumber_(d) {
  return Math.round(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86400000);
}

function tsParseDate_(text) {
  const m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(String(text).trim());
  if (!m) { return null; }
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return (d.getMonth() === Number(m[2]) - 1) ? d : null;
}

/** Broker commission + SEBON + DP for a trade of `amount` Rs. Mirrors the sheet formulas. */
function tsCharges_(amount, dp, s) {
  if (!(amount > 0)) { return 0; }
  let rate = s.slabRate[0];
  for (let i = 0; i < s.slabFrom.length; i++) {
    if (amount >= s.slabFrom[i]) { rate = s.slabRate[i]; }
  }
  return Math.max(s.commMin, amount * rate) + amount * s.sebonPct + dp;
}

function tsRound_(x, dp) { const f = Math.pow(10, dp === undefined ? 2 : dp); return Math.round(x * f) / f; }

/** Full profit/loss breakdown of a sale. p = {qty, wacc, exitPrice, buyDate|null, sellDate}. */
function tsCalcSale_(p, s) {
  const buyAmt = p.qty * p.wacc;
  const buyCharges = s.buyIncluded ? 0 : tsCharges_(buyAmt, s.dpBuy, s);
  const sellVal = p.qty * p.exitPrice;
  const sellCharges = tsCharges_(sellVal, s.dpSell, s);
  const days = p.buyDate ? tsDayNumber_(p.sellDate) - tsDayNumber_(p.buyDate) : null;
  const cgtRate = (days !== null && days > s.cgtDays) ? s.cgtLong : s.cgtShort;
  const gain = sellVal - sellCharges - buyAmt - buyCharges;
  const cgt = Math.max(0, gain) * cgtRate;
  const net = gain - cgt;
  const cost = buyAmt + buyCharges;
  return {
    buyAmt: tsRound_(buyAmt), buyCharges: tsRound_(buyCharges), sellVal: tsRound_(sellVal),
    sellCharges: tsRound_(sellCharges), days: days === null ? '' : days, cgtRate: cgtRate,
    cgt: tsRound_(cgt), gross: tsRound_(sellVal - buyAmt), net: tsRound_(net),
    netPct: cost > 0 ? tsRound_(net / cost, 4) : ''
  };
}

// ===========================================================================
// Sheet helpers
// ===========================================================================
function tsStamp_() { return Utilities.formatDate(new Date(), TS_TZ, 'yyyy-MM-dd HH:mm'); }

function tsTodayNpt_() {
  const p = Utilities.formatDate(new Date(), TS_TZ, 'yyyy-MM-dd').split('-');
  return new Date(Number(p[0]), Number(p[1]) - 1, Number(p[2]));
}

function tsHeaderMap_(sheet) {
  const n = sheet.getLastColumn();
  const row = sheet.getRange(1, 1, 1, n).getValues()[0];
  const map = {};
  row.forEach(function (h, i) { if (h !== '') { map[String(h).trim()] = i + 1; } });
  return map;
}

function tsRequireSheet_(name) {
  const sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(name);
  if (!sh) { throw new Error('Tab "' + name + '" not found. Run Trading System > Set up / repair sheets.'); }
  return sh;
}

function tsGetSettings_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const val = function (n) {
    const r = ss.getRangeByName(n);
    if (!r) { throw new Error('Setting "' + n + '" not found. Run Trading System > Set up / repair sheets.'); }
    return r.getValue();
  };
  return {
    commMin: Number(val('COMM_MIN')), sebonPct: Number(val('SEBON_PCT')),
    dpBuy: Number(val('DP_BUY')), dpSell: Number(val('DP_SELL')),
    cgtShort: Number(val('CGT_SHORT')), cgtLong: Number(val('CGT_LONG')), cgtDays: Number(val('CGT_DAYS')),
    buyIncluded: String(val('BUY_CHARGES_INCLUDED')).toUpperCase() === 'YES',
    slabFrom: ss.getRangeByName('SLAB_FROM').getValues().map(function (r) { return Number(r[0]); }),
    slabRate: ss.getRangeByName('SLAB_RATE').getValues().map(function (r) { return Number(r[0]); }),
    alertEmail: String(val('ALERT_EMAIL') || '').trim()
  };
}

function tsRowObject_(sheet, row, map) {
  const vals = sheet.getRange(row, 1, 1, sheet.getLastColumn()).getValues()[0];
  const o = {};
  Object.keys(map).forEach(function (h) { o[h] = vals[map[h] - 1]; });
  return o;
}

function tsFindLiveRow_(live, symbol, account) {
  const map = tsHeaderMap_(live);
  const last = live.getLastRow();
  if (last < 2) { return -1; }
  const vals = live.getRange(2, 1, last - 1, live.getLastColumn()).getValues();
  const s = String(symbol).trim().toUpperCase(), a = String(account).trim().toLowerCase();
  for (let i = 0; i < vals.length; i++) {
    if (String(vals[i][map['Symbol'] - 1]).trim().toUpperCase() === s &&
        String(vals[i][map['Account'] - 1]).trim().toLowerCase() === a) { return i + 2; }
  }
  return -1;
}

function tsSelectedRow_(sheetName) {
  const sh = SpreadsheetApp.getActiveSheet();
  const ui = SpreadsheetApp.getUi();
  if (sh.getName() !== sheetName) {
    ui.alert('Please click a row on the "' + sheetName + '" tab first.');
    return null;
  }
  const row = sh.getActiveRange().getRow();
  if (row < 2) { ui.alert('Please select a data row, not the header.'); return null; }
  return { sheet: sh, row: row };
}

function tsPrompt_(title, message) {
  const ui = SpreadsheetApp.getUi();
  const r = ui.prompt(title, message, ui.ButtonSet.OK_CANCEL);
  return r.getSelectedButton() === ui.Button.OK ? r.getResponseText().trim() : null;
}

// ===========================================================================
// Logging a sale (partial or full)
// ===========================================================================
function logSaleForSelectedPosition() {
  const sel = tsSelectedRow_(TS_TAB.LIVE);
  if (!sel) { return; }
  tsWithLock_(function () { tsLogSale_(sel.sheet, sel.row, {}); });
}

function tsWithLock_(fn) {
  const lock = LockService.getDocumentLock();
  if (!lock.tryLock(15000)) {
    SpreadsheetApp.getUi().alert('The sheet is busy. Please try again in a few seconds.');
    return null;
  }
  try { return fn(); } finally { lock.releaseLock(); }
}

/** Core flow. ctx = {defaultPrice?, alertId?}. Returns the breakdown, or null if cancelled. */
function tsLogSale_(live, row, ctx) {
  const ui = SpreadsheetApp.getUi();
  const map = tsHeaderMap_(live);
  const pos = tsRowObject_(live, row, map);
  const symbol = String(pos['Symbol']).trim().toUpperCase();
  const account = String(pos['Account']).trim();
  const held = Number(pos['Quantity']);
  const wacc = Number(pos['WACC']);
  if (!symbol || !(held > 0) || !(wacc > 0)) {
    ui.alert('This row needs a Symbol, Quantity and WACC before a sale can be logged.');
    return null;
  }
  const lastClose = Number(pos['Last Close']) || null;
  const defPrice = ctx.defaultPrice || lastClose;

  const qtyText = tsPrompt_('Sell ' + symbol + ' (' + account + ')',
    'You hold ' + held + ' shares.\nHow many did you sell?  (leave blank = all ' + held + ')');
  if (qtyText === null) { return null; }
  const qty = qtyText === '' ? held : tsParseNumber_(qtyText);
  if (qty === null || !(qty > 0) || qty > held) { ui.alert('Quantity must be between 1 and ' + held + '.'); return null; }

  const priceText = tsPrompt_('Exit price for ' + symbol,
    'Enter the price per share you actually sold at.' + (defPrice ? '\n(leave blank = ' + defPrice + ')' : ''));
  if (priceText === null) { return null; }
  const exitPrice = priceText === '' ? defPrice : tsParseNumber_(priceText);
  if (!(exitPrice > 0)) { ui.alert('Please enter a valid exit price.'); return null; }

  const dateText = tsPrompt_('Sell date', 'Date of sale as YYYY-MM-DD  (leave blank = today)');
  if (dateText === null) { return null; }
  const sellDate = dateText === '' ? tsTodayNpt_() : tsParseDate_(dateText);
  if (!sellDate) { ui.alert('Date must look like 2026-12-09.'); return null; }

  const settings = tsGetSettings_();
  const buyDate = pos['Buy Date'] instanceof Date ? pos['Buy Date'] : null;
  const calc = tsCalcSale_({ qty: qty, wacc: wacc, exitPrice: exitPrice, buyDate: buyDate, sellDate: sellDate }, settings);
  const remaining = tsRound_(held - qty, 4);

  const headers = TS_COMPLETED_HEADERS;
  const rec = {
    'Trade ID': 'T' + Utilities.formatDate(new Date(), TS_TZ, 'yyyyMMdd-HHmmss') + '-' + symbol,
    'Symbol': symbol, 'Account': account, 'Qty Sold': qty, 'WACC': wacc, 'Buy Date': buyDate || '',
    'Sell Date': sellDate, 'Exit Price': exitPrice, 'Planned Exit Level': pos['Exit Level'] || '',
    'Buy Amount (Rs)': calc.buyAmt, 'Buy Charges (Rs)': calc.buyCharges, 'Sell Value (Rs)': calc.sellVal,
    'Sell Charges (Rs)': calc.sellCharges, 'Holding Days': calc.days, 'CGT Rate': calc.cgtRate,
    'CGT (Rs)': calc.cgt, 'Gross P/L (Rs)': calc.gross, 'Net P/L (Rs)': calc.net, 'Net P/L %': calc.netPct,
    'Remaining Qty': remaining, 'Alert ID': ctx.alertId || '',
    'Notes': buyDate ? '' : 'No Buy Date: short-term CGT rate assumed'
  };
  tsRequireSheet_(TS_TAB.COMPLETED).appendRow(headers.map(function (h) { return rec[h]; }));

  if (remaining > 0) {
    live.getRange(row, map['Quantity']).setValue(remaining);
  } else {
    live.deleteRow(row);
    tsRefreshLive_(live);
  }
  SpreadsheetApp.flush();
  ui.alert('Sale logged',
    symbol + ': sold ' + qty + ' @ ' + exitPrice + '\nGross P/L: Rs ' + calc.gross.toFixed(2) +
    '\nNet P/L after charges and CGT: Rs ' + calc.net.toFixed(2) +
    '\n\n' + (remaining > 0 ? remaining + ' shares remain in Live Positions. Update the Exit Level if needed.'
                            : 'Position closed and removed from Live Positions.') +
    '\nSee the Completed Trades tab.', ui.ButtonSet.OK);
  return calc;
}

// ===========================================================================
// Alert actions
// ===========================================================================
function tsAlertInfo_(sel) {
  const map = tsHeaderMap_(sel.sheet);
  const a = tsRowObject_(sel.sheet, sel.row, map);
  return { map: map, a: a };
}

function alertMarkExecuted() {
  const sel = tsSelectedRow_(TS_TAB.ALERTS);
  if (!sel) { return; }
  tsWithLock_(function () {
    const info = tsAlertInfo_(sel);
    const ui = SpreadsheetApp.getUi();
    if (!info.a['Symbol']) { ui.alert('That row is empty.'); return; }
    const live = tsRequireSheet_(TS_TAB.LIVE);
    const liveRow = tsFindLiveRow_(live, info.a['Symbol'], info.a['Account']);
    if (liveRow === -1) {
      ui.alert(info.a['Symbol'] + ' (' + info.a['Account'] + ') is no longer in Live Positions. If you already logged the sale, set the Action to Executed manually.');
      return;
    }
    const result = tsLogSale_(live, liveRow, { defaultPrice: Number(info.a['Close']) || null, alertId: info.a['Alert ID'] });
    if (result) {
      sel.sheet.getRange(sel.row, info.map['Action']).setValue('Executed');
      sel.sheet.getRange(sel.row, info.map['Resolved On']).setValue(tsStamp_());
    }
  });
}

function alertIgnore() {
  const sel = tsSelectedRow_(TS_TAB.ALERTS);
  if (!sel) { return; }
  tsWithLock_(function () {
    const info = tsAlertInfo_(sel);
    const ui = SpreadsheetApp.getUi();
    if (!info.a['Symbol']) { ui.alert('That row is empty.'); return; }
    sel.sheet.getRange(sel.row, info.map['Action']).setValue('Ignored');
    sel.sheet.getRange(sel.row, info.map['Resolved On']).setValue(tsStamp_());
    ui.alert('Ignored',
      info.a['Symbol'] + ' will stay quiet until you change its Exit Level or the price recovers above it.\n\n' +
      'If this drop was a corporate event (bonus, right, dividend), now update Quantity, WACC and Exit Level for ' +
      info.a['Symbol'] + ' in Live Positions.', ui.ButtonSet.OK);
  });
}

function removeSelectedPosition() {
  const sel = tsSelectedRow_(TS_TAB.LIVE);
  if (!sel) { return; }
  tsWithLock_(function () {
    const ui = SpreadsheetApp.getUi();
    const map = tsHeaderMap_(sel.sheet);
    const p = tsRowObject_(sel.sheet, sel.row, map);
    if (!p['Symbol']) { ui.alert('That row is empty.'); return; }
    const ans = ui.alert('Remove ' + p['Symbol'] + '?',
      'This removes the position WITHOUT recording a sale (use "Log sale" if you sold it). ' +
      'A copy is kept on the Archive tab.', ui.ButtonSet.YES_NO);
    if (ans !== ui.Button.YES) { return; }
    const archive = tsRequireSheet_(TS_TAB.ARCHIVE);
    archive.appendRow([tsStamp_(), p['Symbol'], p['Account'], p['Quantity'], p['WACC'], p['Buy Date'],
                       p['Exit Level'], p['Notes'], 'Removed without sale']);
    sel.sheet.deleteRow(sel.row);
    tsRefreshLive_(sel.sheet);
  });
}

// ===========================================================================
// Automatic edit helper: capital letters + exit-level change log
// ===========================================================================
function onEdit(e) {
  try {
    if (!e || !e.range) { return; }
    const sh = e.range.getSheet();
    if (sh.getName() !== TS_TAB.LIVE) { return; }
    const map = tsHeaderMap_(sh);
    const r1 = e.range.getRow(), r2 = r1 + e.range.getNumRows() - 1;
    const c1 = e.range.getColumn(), c2 = c1 + e.range.getNumColumns() - 1;
    if (r2 < 2) { return; }
    const first = Math.max(r1, 2), count = r2 - first + 1;

    const symCol = map['Symbol'];
    if (symCol >= c1 && symCol <= c2) {
      const rng = sh.getRange(first, symCol, count, 1);
      const vals = rng.getValues();
      let changed = false;
      const out = vals.map(function (v) {
        const t = String(v[0]).trim().toUpperCase();
        if (t !== String(v[0])) { changed = true; }
        return [t];
      });
      if (changed) { rng.setValues(out); }
    }

    const lvlCol = map['Exit Level'];
    if (lvlCol >= c1 && lvlCol <= c2) {
      const single = e.range.getNumRows() === 1 && e.range.getNumColumns() === 1;
      const oldVal = single ? (e.oldValue === undefined ? '' : e.oldValue) : '(bulk edit)';
      const log = sh.getParent().getSheetByName(TS_TAB.LEVELLOG);
      if (!log) { return; }
      const levels = sh.getRange(first, lvlCol, count, 1).getValues();
      const ids = sh.getRange(first, 1, count, 2).getValues();
      const lines = [];
      for (let i = 0; i < count; i++) {
        if (String(levels[i][0]) !== String(oldVal) && ids[i][0] !== '') {
          lines.push([tsStamp_(), ids[i][0], ids[i][1], oldVal, levels[i][0]]);
        }
      }
      if (lines.length) { log.getRange(log.getLastRow() + 1, 1, lines.length, 5).setValues(lines); }
    }
  } catch (err) {
    // never block editing because of a helper
  }
}

// ===========================================================================
// E-mail
// ===========================================================================
function tsPct_(x) { return (Number(x) * 100).toFixed(2) + '%'; }
function tsNum_(x) { return x === '' || x === null || x === undefined ? '-' : Number(x).toFixed(2); }

function tsFormatAlert_(a) {
  const lines = [];
  lines.push(a['Symbol'] + ' (' + a['Account'] + ')  -  ' + (a['Type'] === 'REMINDER' ? 'REMINDER' : 'NEW'));
  lines.push('  Session: ' + a['Session Date'] + '   Trigger: ' + a['Trigger']);
  lines.push('  Exit level ' + tsNum_(a['Exit Level']) + '   |   Open ' + tsNum_(a['Open']) + '   |   Close ' +
             tsNum_(a['Close']) + '   |   Low ' + tsNum_(a['Low']));
  const vs = Number(a['Vs Level']);
  lines.push('  Close is ' + (vs < 0 ? tsPct_(-vs) + ' BELOW' : tsPct_(vs) + ' above') + ' your exit level.' +
             (a['Day Change'] !== '' ? '  Day change: ' + tsPct_(a['Day Change']) : ''));
  if (a['Quantity'] !== '' && a['WACC'] !== '') {
    const gp = Number(a['Close']) / Number(a['WACC']) - 1;
    lines.push('  Position: ' + a['Quantity'] + ' shares @ WACC ' + tsNum_(a['WACC']) + '  (about ' + tsPct_(gp) + ' gross at the close)');
  }
  if (a['Note']) { lines.push('  Note: ' + a['Note']); }
  return lines.join('\n');
}

function tsRecipient_() {
  let to = '';
  try { to = tsGetSettings_().alertEmail; } catch (e) { to = ''; }
  return to || Session.getEffectiveUser().getEmail();
}

function sendPendingEmails() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(20000)) { return; }
  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    const alertsSh = ss.getSheetByName(TS_TAB.ALERTS), sysSh = ss.getSheetByName(TS_TAB.SYSTEM);
    if (!alertsSh || !sysSh) { return; }
    const stamp = tsStamp_();

    const aMap = tsHeaderMap_(alertsSh);
    const aLast = alertsSh.getLastRow();
    const toSend = [], skip = [];
    if (aLast >= 2) {
      const vals = alertsSh.getRange(2, 1, aLast - 1, alertsSh.getLastColumn()).getValues();
      vals.forEach(function (v, i) {
        const o = {};
        Object.keys(aMap).forEach(function (h) { o[h] = v[aMap[h] - 1]; });
        if (!o['Symbol'] || String(o['Email Sent']).trim() !== '') { return; }
        const action = String(o['Action']).trim() || 'Pending';
        (action === 'Pending' ? toSend : skip).push({ row: i + 2, o: o });
      });
    }

    const sMap = tsHeaderMap_(sysSh);
    const sLast = sysSh.getLastRow();
    const sysMsgs = [];
    if (sLast >= 2) {
      const vals = sysSh.getRange(2, 1, sLast - 1, sysSh.getLastColumn()).getValues();
      vals.forEach(function (v, i) {
        const o = {};
        Object.keys(sMap).forEach(function (h) { o[h] = v[sMap[h] - 1]; });
        if (o['Message'] && String(o['Email Sent']).trim() === '') { sysMsgs.push({ row: i + 2, o: o }); }
      });
    }

    skip.forEach(function (x) { alertsSh.getRange(x.row, aMap['Email Sent']).setValue('not needed'); });
    if (toSend.length === 0 && sysMsgs.length === 0) { return; }

    const fresh = toSend.filter(function (x) { return x.o['Type'] !== 'REMINDER'; });
    const names = toSend.map(function (x) { return x.o['Symbol']; })
      .filter(function (s, i, arr) { return arr.indexOf(s) === i; });
    let subject;
    if (toSend.length) {
      subject = (fresh.length ? 'NEPSE EXIT ALERT: ' : 'NEPSE reminder: ') + names.join(', ') + ' at/below exit level';
    } else {
      subject = 'NEPSE exit-alert system notice';
    }
    let body = '';
    if (toSend.length) {
      body += 'EXIT LEVEL ALERTS (' + toSend.length + ')\n==============================\n';
      body += toSend.map(function (x) { return tsFormatAlert_(x.o); }).join('\n\n') + '\n\n';
      body += 'BEFORE YOU ACT: prices are UNADJUSTED. If the drop looks unusual, check for a bonus, right share,\n' +
              'dividend or book closure. In the sheet use Trading System > "Alert: mark executed" after you sell,\n' +
              'or "Alert: ignore this time" (then fix Quantity / WACC / Exit Level if it was a corporate event).\n\n';
    }
    if (sysMsgs.length) {
      body += 'SYSTEM NOTICES (' + sysMsgs.length + ')\n==============================\n';
      body += sysMsgs.map(function (x) { return '- ' + x.o['Message']; }).join('\n') + '\n\n';
    }
    body += 'Open the sheet: ' + ss.getUrl();

    MailApp.sendEmail(tsRecipient_(), subject, body);
    toSend.forEach(function (x) { alertsSh.getRange(x.row, aMap['Email Sent']).setValue(stamp); });
    sysMsgs.forEach(function (x) { sysSh.getRange(x.row, sMap['Email Sent']).setValue(stamp); });
  } finally {
    lock.releaseLock();
  }
}

function sendTestEmail() {
  const to = tsRecipient_();
  MailApp.sendEmail(to, 'NEPSE exit alerts - test email',
    'This is a test. If you can read this, alert emails will reach this address.\n' +
    SpreadsheetApp.getActiveSpreadsheet().getUrl());
  SpreadsheetApp.getUi().alert('Test email sent to ' + to + '. Check your inbox (and spam).');
}

function installTriggers() {
  const old = ['sendPendingEmails', 'sendDailyAlerts'];
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (old.indexOf(t.getHandlerFunction()) !== -1) { ScriptApp.deleteTrigger(t); }
  });
  ScriptApp.newTrigger('sendPendingEmails').timeBased().everyMinutes(15).create();
  SpreadsheetApp.getUi().alert('Email trigger installed.',
    'New alerts are emailed within about 15 minutes of the daily GitHub job writing them.\n' +
    'The old daily trigger (if any) was removed.', SpreadsheetApp.getUi().ButtonSet.OK);
}
