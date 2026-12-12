// Loads Setup.gs + Code.gs into one Node context so pure functions can be tested.
const fs = require('fs'), vm = require('vm'), path = require('path');
const dir = path.join(__dirname, '..', 'apps_script');
const code = fs.readFileSync(path.join(dir, 'Setup.gs'), 'utf8') + '\n' + fs.readFileSync(path.join(dir, 'Code.gs'), 'utf8');
const ctx = vm.createContext({ console, Math, Date, Number, String, Object, Array, JSON, isFinite, Error });
vm.runInContext(code, ctx);
module.exports = (expr) => vm.runInContext(expr, ctx);
