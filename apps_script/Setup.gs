/**
 * NEPSE Exit Alerts - Setup.gs
 * ---------------------------------------------------------------------------
 * Builds and repairs every tab of the sheet: headers, formulas, dropdowns,
 * colours and the editable charges table. SAFE TO RE-RUN at any time:
 *   - it never overwrites values you typed into Live Positions, Alerts,
 *     Completed Trades, Archive or Settings;
 *   - it only re-writes the formula columns and formatting.
 * Run it from the menu:  Trading System > Set up / repair sheets
 *
 * This file and Code.gs REPLACE all of your old Apps Script files.
 */

const TS_TAB = {
  LIVE: 'Live Positions', ALERTS: 'Alerts', COMPLETED: 'Completed Trades',
  SUMMARY: 'Summary', SETTINGS: 'Settings', PRICES: 'Prices',
  SYSTEM: 'System Alerts', LEVELLOG: 'Exit Level Log', ARCHIVE: 'Archive',
  STATUS: 'Status'
};

const TS_LIVE_ROWS = 300;   // rows of ready-made formulas on Live Positions
const TS_COLORS = {
  header: '#1F2A38', headerFont: '#FFFFFF', calcHeader: '#3C4655',
  green: '#1E8E3E', red: '#D93025', redBg: '#FBE0DE', amberBg: '#FCEFD9',
  amberFont: '#8A5A00', dimBg: '#F1F3F4', dimFont: '#9AA0A6', border: '#C9CED6'
};

// ---- Column schemas (single source of truth for every formula) -------------
const TS_LIVE = [
  { h: 'Symbol', input: true, w: 80, fmt: '@', note: 'NEPSE symbol, e.g. NABIL. Type or paste in the next empty row. Converted to capitals automatically.' },
  { h: 'Account', input: true, w: 95, note: 'Pick from the list (names are set on the Settings tab).' },
  { h: 'Quantity', input: true, w: 75, fmt: '#,##0.####', note: 'Shares you hold now. After a bonus/right issue, type the new total here.' },
  { h: 'WACC', input: true, w: 80, fmt: '#,##0.00', note: 'Your weighted average cost per share. For extra buys: (old qty x old WACC + new qty x new price) / total qty. After a bonus, type the adjusted WACC.' },
  { h: 'Buy Date', input: true, w: 90, fmt: 'yyyy-mm-dd', note: 'Used only to choose the CGT rate (more than 365 days = lower rate). If you added to the position, using the most recent buy date is the conservative choice.' },
  { h: 'Exit Level', input: true, w: 80, fmt: '#,##0.00', note: 'Your hard stop. You are emailed when a day\'s OPEN or CLOSE is at or below this price. Update it whenever your levels change.' },
  { h: 'Notes', input: true, w: 160 },
  { h: 'Amount (Rs)', w: 100, fmt: '#,##0.00' },
  { h: 'Buy Charges (Rs)', w: 95, fmt: '#,##0.00', note: 'Estimated buy-side broker commission + SEBON + DP. 0 if you set "Entry price already includes buy charges" to YES on Settings.' },
  { h: 'Last Open', w: 80, fmt: '#,##0.00' },
  { h: 'Last Close', w: 80, fmt: '#,##0.00' },
  { h: 'Price Date', w: 90, fmt: '@' },
  { h: 'Market Value (Rs)', w: 105, fmt: '#,##0.00' },
  { h: 'Gross P/L (Rs)', w: 100, fmt: '#,##0.00' },
  { h: 'Gross P/L %', w: 80, fmt: '0.00%' },
  { h: 'Sell Charges (Rs)', w: 95, fmt: '#,##0.00', note: 'Estimated charges if you sold everything at the last close.' },
  { h: 'CGT (Rs)', w: 85, fmt: '#,##0.00', note: 'Estimated capital gains tax if sold at the last close (only on a gain).' },
  { h: 'Net P/L (Rs)', w: 100, fmt: '#,##0.00', note: 'Profit/loss after buy charges, sell charges and CGT, if sold at the last close.' },
  { h: 'Net P/L %', w: 80, fmt: '0.00%' },
  { h: 'Day P/L (Rs)', w: 95, fmt: '#,##0.00', note: 'Change in value since the previous close (0 if the stock did not trade in the latest session).' },
  { h: 'Days Held', w: 70, fmt: '#,##0' },
  { h: 'Vs Exit Level', w: 90, fmt: '0.00%', note: 'How far the last close is above (+) or below (-) your exit level.' },
  { h: 'Status', w: 150 }
];

const TS_ALERT_HEADERS = [
  'Alert ID', 'Created', 'Session Date', 'Symbol', 'Account', 'Quantity', 'WACC',
  'Exit Level', 'Open', 'Close', 'Low', 'Day Change', 'Vs Level', 'Trigger',
  'Type', 'Action', 'Resolved On', 'Email Sent', 'Note'
];
const TS_ALERT_WIDTHS = [150, 120, 95, 80, 95, 75, 80, 80, 75, 75, 75, 85, 80, 190, 85, 95, 120, 120, 300];
const TS_ALERT_ACTIONS = ['Pending', 'Ignored', 'Executed', 'Re-armed', 'Auto-cleared', 'Superseded'];

const TS_PRICES = [
  { h: 'Symbol' }, { h: 'Last Trade Date' }, { h: 'Open' }, { h: 'High' }, { h: 'Low' },
  { h: 'Close' }, { h: 'Prev Close' }, { h: 'Volume' }, { h: 'Traded Latest Session' }
];

const TS_COMPLETED_HEADERS = [
  'Trade ID', 'Symbol', 'Account', 'Qty Sold', 'WACC', 'Buy Date', 'Sell Date', 'Exit Price',
  'Planned Exit Level', 'Buy Amount (Rs)', 'Buy Charges (Rs)', 'Sell Value (Rs)',
  'Sell Charges (Rs)', 'Holding Days', 'CGT Rate', 'CGT (Rs)', 'Gross P/L (Rs)',
  'Net P/L (Rs)', 'Net P/L %', 'Remaining Qty', 'Alert ID', 'Notes'
];
const TS_COMPLETED_FMT = {
  'Qty Sold': '#,##0.####', 'WACC': '#,##0.00', 'Buy Date': 'yyyy-mm-dd', 'Sell Date': 'yyyy-mm-dd',
  'Exit Price': '#,##0.00', 'Planned Exit Level': '#,##0.00', 'Buy Amount (Rs)': '#,##0.00',
  'Buy Charges (Rs)': '#,##0.00', 'Sell Value (Rs)': '#,##0.00', 'Sell Charges (Rs)': '#,##0.00',
  'Holding Days': '#,##0', 'CGT Rate': '0.00%', 'CGT (Rs)': '#,##0.00', 'Gross P/L (Rs)': '#,##0.00',
  'Net P/L (Rs)': '#,##0.00', 'Net P/L %': '0.00%', 'Remaining Qty': '#,##0.####'
};

const TS_SYSTEM_HEADERS = ['Created', 'Key', 'Type', 'Message', 'Email Sent'];
const TS_LEVELLOG_HEADERS = ['Timestamp', 'Symbol', 'Account', 'Old Level', 'New Level'];
const TS_ARCHIVE_HEADERS = ['Removed On', 'Symbol', 'Account', 'Quantity', 'WACC', 'Buy Date', 'Exit Level', 'Notes', 'Reason'];

// ---- Settings rows (label in column A, value in B, name = named range) ------
const TS_SETTINGS = [
  { label: 'Broker commission minimum per trade (Rs)', value: 10, name: 'COMM_MIN', fmt: '#,##0.00',
    note: 'Minimum broker commission on any trade.' },
  { label: 'SEBON fee (% of trade value)', value: 0.00015, name: 'SEBON_PCT', fmt: '0.000%',
    note: 'Charged on both buying and selling.' },
  { label: 'DP charge on each BUY (Rs)', value: 25, name: 'DP_BUY', fmt: '#,##0.00',
    note: 'Sources disagree on whether DP is charged when buying. Check a contract note; set 0 if you are not charged.' },
  { label: 'DP charge on each SELL (Rs)', value: 25, name: 'DP_SELL', fmt: '#,##0.00',
    note: 'Flat charge per company per sale day.' },
  { label: 'CGT rate - held up to the threshold below', value: 0.05, name: 'CGT_SHORT', fmt: '0.00%',
    note: 'Capital gains tax for individuals, short holding. Rates have changed several times in 2026: confirm the current rate.' },
  { label: 'CGT rate - held longer than the threshold', value: 0.0375, name: 'CGT_LONG', fmt: '0.00%',
    note: 'Capital gains tax for individuals, long holding.' },
  { label: 'CGT long-term threshold (days)', value: 365, name: 'CGT_DAYS', fmt: '#,##0',
    note: 'Holding longer than this many days uses the lower CGT rate.' },
  { label: 'Entry price already includes buy charges? (YES/NO)', value: 'NO', name: 'BUY_CHARGES_INCLUDED',
    note: 'NO = the sheet adds estimated buy-side charges on top of your WACC. YES = your WACC already contains them.' },
  { label: 'Remind about pending alerts daily (YES/NO)', value: 'YES', name: 'REMIND_PENDING',
    note: 'YES = an alert you have not acted on is emailed again on each new trading day while the price stays at/below the level.' },
  { label: 'Alert email address (blank = sheet owner)', value: '', name: 'ALERT_EMAIL',
    note: 'Leave blank to email the Google account that owns this sheet.' },
  { label: 'Account 1 name', value: 'Long-term', name: null, note: 'Names shown in the Account dropdown. Change freely before you start.' },
  { label: 'Account 2 name', value: 'Positional', name: null, note: '' }
];
const TS_SLABS_HEADER_ROW = 16;   // header row of the commission slab table
const TS_SLABS = [
  [0, 0.0036], [50000.01, 0.0033], [500000.01, 0.0031], [2000000.01, 0.0027], [10000000.01, 0.0024]
];

// ---- tiny helpers ------------------------------------------------------------
function tsLetter_(n) {
  let s = '';
  while (n > 0) { const m = (n - 1) % 26; s = String.fromCharCode(65 + m) + s; n = Math.floor((n - 1) / 26); }
  return s;
}
function tsIdx_(list, header) {
  for (let i = 0; i < list.length; i++) { if (list[i].h === header) return i + 1; }
  throw new Error('Unknown column ' + header);
}
function tsRef_(list, header, r) { return '$' + tsLetter_(tsIdx_(list, header)) + r; }
function tsAlertRange_(header) {
  const L = tsLetter_(TS_ALERT_HEADERS.indexOf(header) + 1);
  return 'Alerts!$' + L + ':$' + L;
}
function tsPriceLookup_(r, header) {
  const col = tsLetter_(tsIdx_(TS_PRICES, header));
  const sym = tsLetter_(tsIdx_(TS_PRICES, 'Symbol'));
  return 'IFERROR(INDEX(Prices!$' + col + ':$' + col + ',MATCH(TRIM($A' + r + '),Prices!$' + sym + ':$' + sym + ',0)),"")';
}
function tsChargesExpr_(amt, dpName) {
  return 'IF(' + amt + '>0,MAX(COMM_MIN,' + amt + '*LOOKUP(' + amt + ',SLAB_FROM,SLAB_RATE))+' +
         amt + '*SEBON_PCT+' + dpName + ',0)';
}

/** Formulas for the calculated columns of one Live Positions row (in column order). */
function tsLiveFormulas_(r) {
  const R = function (h) { return tsRef_(TS_LIVE, h, r); };
  const A = R('Symbol'), B = R('Account'), C = R('Quantity'), E = R('Buy Date'), F = R('Exit Level');
  const amt = R('Amount (Rs)'), buy = R('Buy Charges (Rs)'), open = R('Last Open'), close = R('Last Close');
  const mv = R('Market Value (Rs)'), gross = R('Gross P/L (Rs)'), sell = R('Sell Charges (Rs)');
  const cgt = R('CGT (Rs)'), net = R('Net P/L (Rs)');
  const f = {};
  f['Amount (Rs)'] = '=IF(OR(' + A + '="",' + C + '="",' + R('WACC') + '=""),"",' + C + '*' + R('WACC') + ')';
  f['Buy Charges (Rs)'] = '=IF(' + amt + '="","",IF(BUY_CHARGES_INCLUDED="YES",0,' + tsChargesExpr_(amt, 'DP_BUY') + '))';
  f['Last Open'] = '=IF(' + A + '="","",' + tsPriceLookup_(r, 'Open') + ')';
  f['Last Close'] = '=IF(' + A + '="","",' + tsPriceLookup_(r, 'Close') + ')';
  f['Price Date'] = '=IF(' + A + '="","",' + tsPriceLookup_(r, 'Last Trade Date') + ')';
  f['Market Value (Rs)'] = '=IF(OR(' + A + '="",' + close + '="",' + C + '=""),"",' + C + '*' + close + ')';
  f['Gross P/L (Rs)'] = '=IF(OR(' + mv + '="",' + amt + '=""),"",' + mv + '-' + amt + ')';
  f['Gross P/L %'] = '=IF(' + gross + '="","",IF(' + amt + '>0,' + gross + '/' + amt + ',""))';
  f['Sell Charges (Rs)'] = '=IF(' + mv + '="","",' + tsChargesExpr_(mv, 'DP_SELL') + ')';
  f['CGT (Rs)'] = '=IF(OR(' + mv + '="",' + amt + '=""),"",MAX(0,' + mv + '-' + sell + '-' + amt + '-' + buy + ')*' +
    'IF(' + E + '="",CGT_SHORT,IF(TODAY()-' + E + '>CGT_DAYS,CGT_LONG,CGT_SHORT)))';
  f['Net P/L (Rs)'] = '=IF(OR(' + mv + '="",' + amt + '=""),"",' + mv + '-' + sell + '-' + cgt + '-' + amt + '-' + buy + ')';
  f['Net P/L %'] = '=IF(' + net + '="","",IF(' + amt + '+' + buy + '>0,' + net + '/(' + amt + '+' + buy + '),""))';
  f['Day P/L (Rs)'] = '=IF(OR(' + A + '="",' + close + '="",' + C + '=""),"",IF(' + tsPriceLookup_(r, 'Traded Latest Session') +
    '="YES",IF(' + tsPriceLookup_(r, 'Prev Close') + '="",0,(' + close + '-' + tsPriceLookup_(r, 'Prev Close') + ')*' + C + '),0))';
  f['Days Held'] = '=IF(OR(' + A + '="",' + E + '=""),"",TODAY()-' + E + ')';
  f['Vs Exit Level'] = '=IF(OR(' + close + '="",' + F + '=""),"",IF(' + F + '>0,(' + close + '-' + F + ')/' + F + ',""))';
  const ignoredCount = 'COUNTIFS(' + tsAlertRange_('Symbol') + ',' + A + ',' + tsAlertRange_('Account') + ',' + B + ',' +
    tsAlertRange_('Exit Level') + ',' + F + ',' + tsAlertRange_('Action') + ',"Ignored")';
  f['Status'] = '=IF(' + A + '="","",IF(' + close + '="","NO PRICE",IF(N(' + F + ')<=0,"NO EXIT LEVEL",' +
    'IF(OR(' + close + '<=' + F + ',' + open + '<=' + F + '),IF(' + ignoredCount + '>0,"BELOW LEVEL (ignored)","BELOW LEVEL"),' +
    'IF(' + tsPriceLookup_(r, 'Traded Latest Session') + '="YES","OK","OK (no trade today)")))))';
  const out = [];
  TS_LIVE.forEach(function (c) { if (!c.input) { out.push(f[c.h]); } });
  if (out.length !== TS_LIVE.filter(function (c) { return !c.input; }).length || out.indexOf(undefined) !== -1) {
    throw new Error('Formula list does not match column list - check TS_LIVE.');
  }
  return out;
}

function tsSheet_(ss, name) {
  let sh = ss.getSheetByName(name);
  if (!sh) { sh = ss.insertSheet(name); }
  return sh;
}
function tsEnsureRows_(sh, rows) {
  const have = sh.getMaxRows();
  if (have < rows) { sh.insertRowsAfter(have, rows - have); }
}
function tsEnsureCols_(sh, cols) {
  const have = sh.getMaxColumns();
  if (have < cols) { sh.insertColumnsAfter(have, cols - have); }
}
function tsHeaderRow_(sh, headers, bgs) {
  tsEnsureCols_(sh, headers.length);
  const rng = sh.getRange(1, 1, 1, headers.length);
  rng.setValues([headers]);
  rng.setFontFamily('Arial').setFontSize(10).setFontWeight('bold').setFontColor(TS_COLORS.headerFont)
     .setBackground(TS_COLORS.header).setHorizontalAlignment('center').setVerticalAlignment('middle').setWrap(true);
  if (bgs) { bgs.forEach(function (c, i) { if (c) { sh.getRange(1, i + 1).setBackground(c); } }); }
  sh.setFrozenRows(1);
  sh.setRowHeight(1, 40);
}
function tsBody_(sh, nCols, rows) {
  sh.getRange(2, 1, rows - 1, nCols).setFontFamily('Arial').setFontSize(10).setVerticalAlignment('middle');
}
function tsClearProtections_(sh) {
  sh.getProtections(SpreadsheetApp.ProtectionType.RANGE).forEach(function (p) {
    if (p.getDescription() === 'TS calculated') { p.remove(); }
  });
}

// ---- Settings ------------------------------------------------------------------
function tsBuildSettings_(ss) {
  const sh = tsSheet_(ss, TS_TAB.SETTINGS);
  tsEnsureRows_(sh, 40); tsEnsureCols_(sh, 3);
  tsHeaderRow_(sh, ['Setting', 'Value', 'Notes']);
  TS_SETTINGS.forEach(function (s, i) {
    const r = i + 2;
    const labelCell = sh.getRange(r, 1);
    labelCell.setValue(s.label).setFontWeight('bold');
    const valCell = sh.getRange(r, 2);
    if (valCell.isBlank() && s.value !== '') { valCell.setValue(s.value); }   // never overwrite your edits
    if (s.fmt) { valCell.setNumberFormat(s.fmt); }
    valCell.setBackground('#FFF8E1').setHorizontalAlignment('right');
    sh.getRange(r, 3).setValue(s.note || '').setFontColor('#5F6368').setWrap(true);
  });
  const yesNo = SpreadsheetApp.newDataValidation().requireValueInList(['YES', 'NO'], true).setAllowInvalid(false).build();
  ['BUY_CHARGES_INCLUDED', 'REMIND_PENDING'].forEach(function (n) {
    const idx = TS_SETTINGS.findIndex(function (s) { return s.name === n; });
    sh.getRange(idx + 2, 2).setDataValidation(yesNo);
  });

  const h = TS_SLABS_HEADER_ROW;
  sh.getRange(h - 1, 1).setValue('Broker commission slabs - the rate applies to the WHOLE trade value').setFontWeight('bold');
  sh.getRange(h, 1, 1, 2).setValues([['Trade value from (Rs)', 'Commission %']])
    .setFontWeight('bold').setBackground(TS_COLORS.header).setFontColor(TS_COLORS.headerFont);
  TS_SLABS.forEach(function (row, i) {
    const r = h + 1 + i;
    if (sh.getRange(r, 1).isBlank()) { sh.getRange(r, 1).setValue(row[0]); }
    if (sh.getRange(r, 2).isBlank()) { sh.getRange(r, 2).setValue(row[1]); }
    sh.getRange(r, 1).setNumberFormat('#,##0.00').setBackground('#FFF8E1');
    sh.getRange(r, 2).setNumberFormat('0.00%').setBackground('#FFF8E1');
  });
  sh.getRange(h + 1, 3).setValue('Defaults taken from published NEPSE charge guides (late 2026). Charges change rarely, but verify against a recent contract note from your broker and edit any yellow cell.')
    .setWrap(true).setFontColor('#5F6368');
  sh.setColumnWidth(1, 330); sh.setColumnWidth(2, 120); sh.setColumnWidth(3, 520);

  const named = {};
  TS_SETTINGS.forEach(function (s, i) { if (s.name) { named[s.name] = sh.getRange(i + 2, 2); } });
  const acctIdx = TS_SETTINGS.findIndex(function (s) { return s.label === 'Account 1 name'; });
  named['ACCOUNTS'] = sh.getRange(acctIdx + 2, 2, 2, 1);   // the Account 1 and Account 2 value cells
  named['SLAB_FROM'] = sh.getRange(h + 1, 1, TS_SLABS.length, 1);
  named['SLAB_RATE'] = sh.getRange(h + 1, 2, TS_SLABS.length, 1);
  const existing = ss.getNamedRanges();
  Object.keys(named).forEach(function (n) {
    existing.forEach(function (nr) { if (nr.getName() === n) { nr.remove(); } });
    ss.setNamedRange(n, named[n]);
  });
  return sh;
}

// ---- Live Positions -------------------------------------------------------------
function tsFillLiveFormulas_(sh) {
  tsEnsureRows_(sh, TS_LIVE_ROWS + 1);
  const firstCalc = TS_LIVE.findIndex(function (c) { return !c.input; }) + 1;
  const nCalc = TS_LIVE.length - firstCalc + 1;
  const formulas = [];
  for (let r = 2; r <= TS_LIVE_ROWS + 1; r++) { formulas.push(tsLiveFormulas_(r)); }
  sh.getRange(2, firstCalc, TS_LIVE_ROWS, nCalc).setFormulas(formulas);
}

function tsFormatLive_(ss, sh) {
  const n = TS_LIVE.length, last = TS_LIVE_ROWS + 1;
  tsEnsureCols_(sh, n);
  tsHeaderRow_(sh, TS_LIVE.map(function (c) { return c.h; }),
    TS_LIVE.map(function (c) { return c.input ? null : TS_COLORS.calcHeader; }));
  tsBody_(sh, n, last);
  TS_LIVE.forEach(function (c, i) {
    const col = i + 1;
    sh.setColumnWidth(col, c.w);
    if (c.fmt) { sh.getRange(2, col, TS_LIVE_ROWS, 1).setNumberFormat(c.fmt); }
    if (c.note) { sh.getRange(1, col).setNote(c.note); }
    sh.getRange(2, col, TS_LIVE_ROWS, 1).setHorizontalAlignment(
      (c.h === 'Symbol' || c.h === 'Notes' || c.h === 'Status' || c.h === 'Account') ? 'left' : 'right');
  });
  sh.setFrozenColumns(1);

  const L = function (h) { return tsLetter_(tsIdx_(TS_LIVE, h)); };
  const acct = ss.getRangeByName('ACCOUNTS');
  sh.getRange(2, tsIdx_(TS_LIVE, 'Account'), TS_LIVE_ROWS, 1).setDataValidation(
    SpreadsheetApp.newDataValidation().requireValueInRange(acct, true).setAllowInvalid(false)
      .setHelpText('Choose an account name (edit names on the Settings tab).').build());
  ['Quantity', 'WACC', 'Exit Level'].forEach(function (h) {
    sh.getRange(2, tsIdx_(TS_LIVE, h), TS_LIVE_ROWS, 1).setDataValidation(
      SpreadsheetApp.newDataValidation().requireNumberGreaterThan(0).setAllowInvalid(false)
        .setHelpText(h + ' must be a number greater than 0.').build());
  });
  sh.getRange(2, tsIdx_(TS_LIVE, 'Buy Date'), TS_LIVE_ROWS, 1).setDataValidation(
    SpreadsheetApp.newDataValidation().requireDate().setAllowInvalid(false)
      .setHelpText('Enter a date, e.g. 2026-07-06.').build());

  const status = L('Status'), whole = sh.getRange(2, 1, TS_LIVE_ROWS, n);
  const rules = [];
  rules.push(SpreadsheetApp.newConditionalFormatRule()
    .whenFormulaSatisfied('=LEFT($' + status + '2,5)="BELOW"').setBackground(TS_COLORS.redBg).setRanges([whole]).build());
  rules.push(SpreadsheetApp.newConditionalFormatRule()
    .whenFormulaSatisfied('=OR($' + status + '2="NO PRICE",$' + status + '2="NO EXIT LEVEL")')
    .setBackground(TS_COLORS.amberBg).setFontColor(TS_COLORS.amberFont)
    .setRanges([sh.getRange(2, tsIdx_(TS_LIVE, 'Status'), TS_LIVE_ROWS, 1)]).build());
  ['Gross P/L (Rs)', 'Gross P/L %', 'Net P/L (Rs)', 'Net P/L %', 'Day P/L (Rs)'].forEach(function (h) {
    const rg = sh.getRange(2, tsIdx_(TS_LIVE, h), TS_LIVE_ROWS, 1);
    rules.push(SpreadsheetApp.newConditionalFormatRule().whenNumberGreaterThan(0).setFontColor(TS_COLORS.green).setBold(true).setRanges([rg]).build());
    rules.push(SpreadsheetApp.newConditionalFormatRule().whenNumberLessThan(0).setFontColor(TS_COLORS.red).setBold(true).setRanges([rg]).build());
  });
  sh.setConditionalFormatRules(rules);

  tsClearProtections_(sh);
  const firstCalc = TS_LIVE.findIndex(function (c) { return !c.input; }) + 1;
  const prot = sh.getRange(2, firstCalc, TS_LIVE_ROWS, n - firstCalc + 1).protect();
  prot.setDescription('TS calculated').setWarningOnly(true);
}

/** Re-apply formulas, dropdowns and colours (used after rows are added/removed). */
function tsRefreshLive_(sh) {
  tsFillLiveFormulas_(sh);
  tsFormatLive_(SpreadsheetApp.getActiveSpreadsheet(), sh);
}

// ---- other tabs ---------------------------------------------------------------------
function tsBuildAlerts_(ss) {
  const sh = tsSheet_(ss, TS_TAB.ALERTS);
  const rows = 2000;
  tsEnsureRows_(sh, rows);
  tsHeaderRow_(sh, TS_ALERT_HEADERS);
  tsBody_(sh, TS_ALERT_HEADERS.length, rows);
  TS_ALERT_WIDTHS.forEach(function (w, i) { sh.setColumnWidth(i + 1, w); });
  const pct = ['Day Change', 'Vs Level'], num = ['Quantity', 'WACC', 'Exit Level', 'Open', 'Close', 'Low'];
  pct.forEach(function (h) { sh.getRange(2, TS_ALERT_HEADERS.indexOf(h) + 1, rows - 1, 1).setNumberFormat('0.00%'); });
  num.forEach(function (h) { sh.getRange(2, TS_ALERT_HEADERS.indexOf(h) + 1, rows - 1, 1).setNumberFormat('#,##0.00'); });
  ['Created', 'Session Date', 'Resolved On', 'Email Sent'].forEach(function (h) {
    sh.getRange(2, TS_ALERT_HEADERS.indexOf(h) + 1, rows - 1, 1).setNumberFormat('@');
  });
  const actionCol = TS_ALERT_HEADERS.indexOf('Action') + 1;
  sh.getRange(2, actionCol, rows - 1, 1).setDataValidation(
    SpreadsheetApp.newDataValidation().requireValueInList(TS_ALERT_ACTIONS, true).setAllowInvalid(false).build());
  const A = tsLetter_(actionCol), whole = sh.getRange(2, 1, rows - 1, TS_ALERT_HEADERS.length);
  sh.setConditionalFormatRules([
    SpreadsheetApp.newConditionalFormatRule().whenFormulaSatisfied('=AND($D2<>"",OR($' + A + '2="Pending",$' + A + '2=""))')
      .setBackground(TS_COLORS.redBg).setRanges([whole]).build(),
    SpreadsheetApp.newConditionalFormatRule().whenFormulaSatisfied('=AND($D2<>"",$' + A + '2<>"Pending",$' + A + '2<>"")')
      .setBackground(TS_COLORS.dimBg).setFontColor(TS_COLORS.dimFont).setRanges([whole]).build()
  ]);
  return sh;
}

function tsBuildCompleted_(ss) {
  const sh = tsSheet_(ss, TS_TAB.COMPLETED);
  const rows = 3000, n = TS_COMPLETED_HEADERS.length;
  tsEnsureRows_(sh, rows);
  tsHeaderRow_(sh, TS_COMPLETED_HEADERS);
  tsBody_(sh, n, rows);
  TS_COMPLETED_HEADERS.forEach(function (h, i) {
    sh.setColumnWidth(i + 1, h === 'Notes' ? 220 : (h === 'Trade ID' || h === 'Alert ID' ? 150 : 95));
    if (TS_COMPLETED_FMT[h]) { sh.getRange(2, i + 1, rows - 1, 1).setNumberFormat(TS_COMPLETED_FMT[h]); }
  });
  const rules = [];
  ['Gross P/L (Rs)', 'Net P/L (Rs)', 'Net P/L %'].forEach(function (h) {
    const rg = sh.getRange(2, TS_COMPLETED_HEADERS.indexOf(h) + 1, rows - 1, 1);
    rules.push(SpreadsheetApp.newConditionalFormatRule().whenNumberGreaterThan(0).setFontColor(TS_COLORS.green).setBold(true).setRanges([rg]).build());
    rules.push(SpreadsheetApp.newConditionalFormatRule().whenNumberLessThan(0).setFontColor(TS_COLORS.red).setBold(true).setRanges([rg]).build());
  });
  sh.setConditionalFormatRules(rules);
  sh.setFrozenColumns(2);
  return sh;
}

function tsBuildSimple_(ss, name, headers, widths) {
  const sh = tsSheet_(ss, name);
  tsEnsureRows_(sh, 500);
  tsHeaderRow_(sh, headers);
  tsBody_(sh, headers.length, 500);
  widths.forEach(function (w, i) { sh.setColumnWidth(i + 1, w); });
  return sh;
}

function tsBuildPrices_(ss) {
  const sh = tsSheet_(ss, TS_TAB.PRICES);
  const headers = TS_PRICES.map(function (c) { return c.h; });
  tsEnsureRows_(sh, 600);
  tsHeaderRow_(sh, headers);
  tsBody_(sh, headers.length, 600);
  sh.setTabColor('#9AA0A6');
  sh.getRange(1, 1).setNote('Written by the daily GitHub job. Do not edit this tab.');
  return sh;
}

function tsBuildSummary_(ss) {
  const sh = tsSheet_(ss, TS_TAB.SUMMARY);
  tsEnsureRows_(sh, 20); tsEnsureCols_(sh, 10);
  sh.clear();
  sh.setConditionalFormatRules([]);
  const liveCol = function (h) { const L = tsLetter_(tsIdx_(TS_LIVE, h)); return "'" + TS_TAB.LIVE + "'!$" + L + ':$' + L; };
  const compCol = function (h) { const L = tsLetter_(TS_COMPLETED_HEADERS.indexOf(h) + 1); return "'" + TS_TAB.COMPLETED + "'!$" + L + ':$' + L; };
  sh.getRange('A1').setValue('Portfolio Summary').setFontSize(16).setFontWeight('bold');
  sh.getRange('A2').setValue('Live figures. "Net" = after estimated charges and CGT if every position were sold at the last close.')
    .setFontColor('#5F6368').setFontStyle('italic');
  const headers = ['Account', 'Open Positions', 'Invested (Rs)', 'Market Value (Rs)', 'Gross Unrealized (Rs)',
                   'Net Unrealized (Rs)', "Today's P/L (Rs)", 'Completed Trades', 'Realized Net (Rs)', 'Total Net (Rs)'];
  sh.getRange(4, 1, 1, headers.length).setValues([headers]).setFontWeight('bold').setBackground(TS_COLORS.header)
    .setFontColor(TS_COLORS.headerFont).setHorizontalAlignment('center').setWrap(true);
  sh.setRowHeight(4, 36);
  const defs = [
    { r: 5, all: true },
    { r: 6, all: false, label: '=INDEX(ACCOUNTS,1)' },
    { r: 7, all: false, label: '=INDEX(ACCOUNTS,2)' }
  ];
  defs.forEach(function (d) {
    const r = d.r;
    const sumLive = function (h) { return d.all ? '=SUM(' + liveCol(h) + ')' : '=SUMIFS(' + liveCol(h) + ',' + liveCol('Account') + ',$A' + r + ')'; };
    if (d.all) { sh.getRange(r, 1).setValue('All accounts'); } else { sh.getRange(r, 1).setFormula(d.label); }
    sh.getRange(r, 2).setFormula(d.all ? '=COUNTA(' + "'" + TS_TAB.LIVE + "'!$A$2:$A)"
      : '=COUNTIFS(' + liveCol('Account') + ',$A' + r + ',' + liveCol('Symbol') + ',"?*")');
    sh.getRange(r, 3).setFormula(sumLive('Amount (Rs)'));
    sh.getRange(r, 4).setFormula(sumLive('Market Value (Rs)'));
    sh.getRange(r, 5).setFormula(sumLive('Gross P/L (Rs)'));
    sh.getRange(r, 6).setFormula(sumLive('Net P/L (Rs)'));
    sh.getRange(r, 7).setFormula(sumLive('Day P/L (Rs)'));
    sh.getRange(r, 8).setFormula(d.all ? '=COUNTA(' + "'" + TS_TAB.COMPLETED + "'!$A$2:$A)"
      : '=COUNTIFS(' + compCol('Account') + ',$A' + r + ')');
    sh.getRange(r, 9).setFormula(d.all ? '=SUM(' + compCol('Net P/L (Rs)') + ')'
      : '=SUMIFS(' + compCol('Net P/L (Rs)') + ',' + compCol('Account') + ',$A' + r + ')');
    sh.getRange(r, 10).setFormula('=F' + r + '+I' + r);
  });
  sh.getRange('A5:J7').setFontFamily('Arial').setFontSize(11);
  sh.getRange('A5:A7').setFontWeight('bold');
  sh.getRange('B5:B7').setNumberFormat('#,##0');
  sh.getRange('H5:H7').setNumberFormat('#,##0');
  sh.getRange('C5:G7').setNumberFormat('#,##0.00');
  sh.getRange('I5:J7').setNumberFormat('#,##0.00');
  sh.getRange('A5:J5').setBackground(TS_COLORS.dimBg);
  sh.setColumnWidth(1, 150);
  for (let c = 2; c <= 10; c++) { sh.setColumnWidth(c, 130); }
  const rules = [];
  [sh.getRange('E5:G7'), sh.getRange('I5:J7')].forEach(function (rg) {
    rules.push(SpreadsheetApp.newConditionalFormatRule().whenNumberGreaterThan(0).setFontColor(TS_COLORS.green).setBold(true).setRanges([rg]).build());
    rules.push(SpreadsheetApp.newConditionalFormatRule().whenNumberLessThan(0).setFontColor(TS_COLORS.red).setBold(true).setRanges([rg]).build());
  });
  sh.setConditionalFormatRules(rules);
  return sh;
}

// ---- entry point ----------------------------------------------------------------------------
function setupSheets() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  const ui = SpreadsheetApp.getUi();
  tsBuildSettings_(ss);                                   // first: formulas depend on its named ranges
  tsBuildPrices_(ss);
  tsBuildAlerts_(ss);
  const live = tsSheet_(ss, TS_TAB.LIVE);
  tsFillLiveFormulas_(live);
  tsFormatLive_(ss, live);
  tsBuildCompleted_(ss);
  tsBuildSimple_(ss, TS_TAB.SYSTEM, TS_SYSTEM_HEADERS, [130, 200, 110, 600, 130]);
  tsBuildSimple_(ss, TS_TAB.LEVELLOG, TS_LEVELLOG_HEADERS, [130, 90, 100, 90, 90]);
  tsBuildSimple_(ss, TS_TAB.ARCHIVE, TS_ARCHIVE_HEADERS, [130, 90, 100, 80, 80, 90, 80, 200, 200]);
  tsBuildSummary_(ss);
  tsSheet_(ss, TS_TAB.STATUS);

  const order = [TS_TAB.LIVE, TS_TAB.ALERTS, TS_TAB.COMPLETED, TS_TAB.SUMMARY, TS_TAB.SETTINGS,
                 TS_TAB.PRICES, TS_TAB.STATUS, TS_TAB.SYSTEM, TS_TAB.LEVELLOG, TS_TAB.ARCHIVE];
  order.forEach(function (name, i) {
    ss.setActiveSheet(ss.getSheetByName(name));
    ss.moveActiveSheet(i + 1);
  });
  ss.setActiveSheet(ss.getSheetByName(TS_TAB.LIVE));
  ui.alert('Setup finished.',
    'Next: check the charges on the Settings tab, then paste your holdings into Live Positions (columns A-G).\n\n' +
    'Run "Install email trigger" from the Trading System menu once, if you have not already.',
    ui.ButtonSet.OK);
}
