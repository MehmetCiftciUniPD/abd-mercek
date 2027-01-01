'use strict';
// The calendar screen's rows by day (Node test: tests/frontend/calendar.test.cjs). The same file serves both sites.
// An item: { k: kind, c: code, d: 'YYYY-MM-DD', ... }; the page writes the sentences.
(function () {
const DAY = 864e5, at = iso => Date.parse(iso + 'T00:00:00Z');
const daysTo = (iso, today) => Math.round((at(iso) - at(today)) / DAY);
const add = (iso, n) => new Date(at(iso) + n * DAY).toISOString().slice(0, 10);
const FULL = new Intl.DateTimeFormat('tr-TR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
const SHORT = new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'short', timeZone: 'UTC' });
const full = iso => FULL.format(at(iso)), short = iso => SHORT.format(at(iso));
// "bugün", "yarın", "12 gün sonra"; an event that began earlier (rights still open) stands under today.
const away = n => n <= 0 ? 'bugün' : n === 1 ? 'yarın' : `${n} gün sonra`;
// The calendar day in a market's own time zone, not the reader's.
const todayIn = (zone, now) => new Intl.DateTimeFormat('en-CA', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(now || new Date());
// days: null = everything ahead. kinds: null = all; only: null or a Set of codes; big: codes' size for the order in a day.
function byDay(items, { today, days = null, kinds = null, only = null, size = {} }) {
  const last = days === null ? '9999' : add(today, days), out = new Map();
  for (const x of items) {
    if ((x.to || x.d) < today || x.d > last || (kinds && !kinds.includes(x.k)) || (only && !only.has(x.c))) continue;
    const d = x.d < today ? today : x.d;
    if (!out.has(d)) out.set(d, new Map());
    const kinds_ = out.get(d); if (!kinds_.has(x.k)) kinds_.set(x.k, []);
    kinds_.get(x.k).push(x);
  }
  return [...out].sort((a, b) => a[0].localeCompare(b[0])).map(([d, m]) => ({
    d, n: daysTo(d, today), kinds: [...m].map(([k, rows]) => ({ k, rows: rows.sort((a, b) => (size[b.c] || 0) - (size[a.c] || 0) || a.c.localeCompare(b.c)) })) }));
}
// BIST: calendar.json's three lists as items; `size` orders companies, `price` gives a dividend's share of the price.
const items = doc => [...(doc.rep || []).map(x => ({ ...x, k: 'rep' })), ...(doc.div || []).map(x => ({ ...x, k: 'div' })), ...(doc.cap || []).map(x => ({ ...x, kind: x.k, k: 'cap' }))];
const TL = new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 4 }), PCT = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 1 });
function sentence(x, price) {
  if (x.k === 'div') return [`temettüsüz işlem görmeye başlar`, x.g ? `hisse başına brüt ${TL.format(x.g)} TL${price > 0 ? ` (%${PCT.format(x.g / price * 100)})` : ''}` : '',
    x.part ? x.part.replace('Taksit', 'taksit') : '', x.pay ? `ödeme ${short(x.pay)}` : '', x.firm ? '' : 'öneri: genel kurul henüz onaylamadı'].filter(Boolean).join(' · ');
  if (x.k === 'cap') return x.kind === 'rights' ? [`rüçhan hakkı kullanımı ${short(x.d)} – ${short(x.to)}`, x.pct ? `%${PCT.format(x.pct)} bedelli` : ''].filter(Boolean).join(' · ')
    : [`bedelsiz pay alma hakkı başlar`, x.pct ? `%${PCT.format(x.pct)} bedelsiz` : ''].filter(Boolean).join(' · ');
  return '';
}
// Companies whose same report came out within the next `days` a year ago: a record of last year, not a date for this one.
function lastYear(rep, today, days) {
  return rep.filter(x => x.last).map(x => ({ ...x, same: add(x.last, 365) })).filter(x => x.same >= today && x.same <= add(today, days) && x.d >= today)
    .sort((a, b) => a.last.localeCompare(b.last) || a.c.localeCompare(b.c));
}
const by = (list, key) => { const m = new Map(); for (const x of list) m.has(x[key]) ? m.get(x[key]).push(x) : m.set(x[key], [x]); return [...m]; };
const api = { by, items, sentence, lastYear, byDay, daysTo, add, full, short, away, todayIn };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
globalThis.EventCalendar = api;
})();
