'use strict';
// TradingView's free embeddable Advanced Chart for a company (drawing tools, indicators, intervals), loaded from
// TradingView when its box in the company file scrolls into view (site/page.html tvChart). Its data (delayed, as TradingView states on the chart) stays inside TradingView's own
// frame; this page reads nothing from it and none of its numbers enter the site's analysis.
(function () {
const SCRIPT = 'https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js';
const FRAME = /^https:\/\/([a-z0-9-]+\.)?tradingview(-widget)?\.com\//;
const FAIL_MS = 15e3;

// The site's symbol (BRK-B or BRK.B) as TradingView writes it (BRK.B), or null.
function tvSymbol(sym) {
  if (typeof sym !== 'string') return null;
  const t = sym.trim().toUpperCase().replace(/-/g, '.');
  return /^[A-Z][A-Z0-9]{0,6}(\.[A-Z])?$/.test(t) ? t : null;
}
function chartUrl(symbol) { return 'https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(symbol); }

function config(symbol, { light = false, background } = {}) {
  return {
    // One year: with a longer range TradingView switches from daily to weekly candles by itself.
    autosize: true, symbol, interval: 'D', range: '12M', timezone: 'America/New_York', locale: 'tr', theme: light ? 'light' : 'dark', style: '1',
    ...(background ? { backgroundColor: background } : {}),
    hide_side_toolbar: false, hide_top_toolbar: false, withdateranges: true, save_image: true, allow_symbol_change: false,
    calendar: false, details: false, hotlist: false, studies: ['STD;RSI'], support_host: 'https://www.tradingview.com',
  };
}

// Puts the widget into box. onFail() once when its script errors or no TradingView frame appears in FAIL_MS.
// Returns a function that removes it. env is for tests.
function mount(box, cfg, onFail, env = {}) {
  const doc = env.document || document;
  const later = env.setTimeout || ((f, ms) => setTimeout(f, ms)), cancel = env.clearTimeout || (id => clearTimeout(id));
  box.textContent = '';
  const wrap = doc.createElement('div'), inner = doc.createElement('div'), credit = doc.createElement('div'), link = doc.createElement('a'), s = doc.createElement('script');
  wrap.className = 'tradingview-widget-container';
  inner.className = 'tradingview-widget-container__widget';
  credit.className = 'tradingview-widget-copyright';
  link.href = 'https://www.tradingview.com/'; link.target = '_blank'; link.rel = 'noopener noreferrer nofollow';
  link.textContent = 'Grafik ve verisi: TradingView';
  credit.appendChild(link);
  s.src = SCRIPT; s.async = true;
  s.textContent = JSON.stringify(cfg);          // the embed script reads its settings from its own text
  let done = false;
  const fail = () => { if (done) return; done = true; cancel(timer); onFail(); };
  s.onerror = fail;
  const timer = later(() => { const f = wrap.querySelector('iframe'); if (!f || !FRAME.test(f.src || '')) fail(); else done = true; }, FAIL_MS);
  wrap.appendChild(inner); wrap.appendChild(credit); wrap.appendChild(s);
  box.appendChild(wrap);
  return () => { done = true; cancel(timer); box.textContent = ''; };
}

const MercekTV = { SCRIPT, FRAME, FAIL_MS, tvSymbol, chartUrl, config, mount };
if (typeof window !== 'undefined') window.MercekTV = MercekTV;
if (typeof module !== 'undefined') module.exports = MercekTV;
})();
