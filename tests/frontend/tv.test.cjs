// TradingView chart embed of the company file (site/static/tv.js), with a fake document and timers.
const assert = require('assert');
const fs = require('fs'), path = require('path'), vm = require('vm');
const context = { module: { exports: {} }, Math, Date, JSON, String, Number, Object, Array, Set, Map, Promise, Error, encodeURIComponent, globalThis: {} };
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.join(__dirname, '../../site/static/tv.js'), 'utf8'), context);
const T = context.module.exports;

assert.strictEqual(T.tvSymbol('AAPL'), 'AAPL');
assert.strictEqual(T.tvSymbol('BRK-B'), 'BRK.B');
assert.strictEqual(T.tvSymbol('brk.b'), 'BRK.B');
assert.strictEqual(T.tvSymbol('A"B'), null);
assert.strictEqual(T.tvSymbol(''), null);
assert.strictEqual(T.tvSymbol(null), null);
assert.strictEqual(T.chartUrl('BRK.B'), 'https://www.tradingview.com/chart/?symbol=BRK.B');
const c = T.config('AAPL', { light: true, background: '#ffffff' });
assert.strictEqual(c.symbol, 'AAPL'); assert.strictEqual(c.theme, 'light'); assert.strictEqual(c.backgroundColor, '#ffffff');
assert.strictEqual(c.hide_side_toolbar, false, 'drawing tools'); assert.strictEqual(c.allow_symbol_change, false); assert.strictEqual(c.locale, 'tr');
assert.strictEqual(T.config('AAPL').theme, 'dark'); assert.strictEqual(T.config('AAPL').range, '12M');   // longer than a year and TradingView draws weekly candles
 assert.strictEqual('backgroundColor' in T.config('AAPL'), false);

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.className = ''; this._text = ''; }
  appendChild(n) { this.children.push(n); return n; }
  set textContent(v) { this._text = v; if (v === '') this.children = []; }
  get textContent() { return this._text; }
  querySelector(sel) { const walk = n => { for (const ch of n.children) { if (ch.tag === sel) return ch; const f = walk(ch); if (f) return f; } return null; }; return walk(this); }
}
let id = 0; const timers = new Map();
const env = { document: { createElement: t => new Node(t) }, setTimeout: (f) => { timers.set(++id, f); return id; }, clearTimeout: i => timers.delete(i) };
const fire = () => { for (const [i, f] of [...timers]) { timers.delete(i); f(); } };
let fails = 0;
const box = new Node('div');
T.mount(box, c, () => fails++, env);
const wrap = box.children[0], script = wrap.children.find(n => n.tag === 'script');
assert.strictEqual(script.src, T.SCRIPT);
assert.strictEqual(JSON.parse(script.textContent).symbol, 'AAPL');
assert.ok(wrap.children.some(n => n.className === 'tradingview-widget-copyright'), 'credit link');
const f = new Node('iframe'); f.src = 'https://www.tradingview-widget.com/embed-widget/advanced-chart/'; wrap.children[0].appendChild(f);
fire(); assert.strictEqual(fails, 0);
const b2 = new Node('div'); T.mount(b2, c, () => fails++, env); fire(); assert.strictEqual(fails, 1, 'no frame: failure');
b2.children[0].children.find(n => n.tag === 'script').onerror(); assert.strictEqual(fails, 1, 'once');
const b3 = new Node('div'); const off = T.mount(b3, c, () => fails++, env); off(); fire();
assert.strictEqual(fails, 1); assert.strictEqual(b3.children.length, 0); assert.strictEqual(timers.size, 0);
console.log('tv tests passed');
