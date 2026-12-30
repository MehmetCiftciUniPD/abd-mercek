'use strict';
const test = require('node:test'), assert = require('node:assert/strict');
require('../../site/static/calendar.js');
const C = globalThis.EventCalendar;
const items = [
  { k: 'rep', c: 'BIG', d: '2027-03-11' }, { k: 'rep', c: 'SMALL', d: '2027-03-11' }, { k: 'rep', c: 'LATE', d: '2026-12-31' },
  { k: 'div', c: 'SMALL', d: '2027-01-05' }, { k: 'cap', c: 'OPEN', d: '2026-12-20', to: '2027-01-03' }, { k: 'div', c: 'GONE', d: '2026-12-29' }];
test('days in order, larger companies first, past events left out', () => {
  const out = C.byDay(items, { today: '2026-12-30', size: { BIG: 9, SMALL: 1 } });
  assert.deepEqual(out.map(x => [x.d, x.n]), [['2026-12-30', 0], ['2026-12-31', 1], ['2027-01-05', 6], ['2027-03-11', 71]]);
  assert.equal(out[0].kinds[0].rows[0].c, 'OPEN');   // rights still open stand under today
  assert.deepEqual(out[3].kinds[0].rows.map(x => x.c), ['BIG', 'SMALL']);
});
test('window, kind and watch list', () => {
  const o = { today: '2026-12-30' }, codes = x => x.flatMap(d => d.kinds.flatMap(k => k.rows.map(r => r.c)));
  assert.deepEqual(codes(C.byDay(items, { ...o, days: 7 })), ['OPEN', 'LATE', 'SMALL']);
  assert.deepEqual(codes(C.byDay(items, { ...o, kinds: ['div'] })), ['SMALL']);
  assert.deepEqual(codes(C.byDay(items, { ...o, only: new Set(['BIG']) })), ['BIG']);
  assert.deepEqual(C.byDay([], o), []);
});
test('the day is the market’s, and is said in words', () => {
  const night = new Date('2026-12-30T22:30:00Z');
  assert.equal(C.todayIn('Europe/Istanbul', night), '2026-12-31'); assert.equal(C.todayIn('America/New_York', night), '2026-12-30');
  assert.deepEqual([0, 1, 5].map(C.away), ['bugün', 'yarın', '5 gün sonra']);
  assert.match(C.full('2027-03-11'), /11 Mart 2027.*Perşembe/); assert.equal(C.short('2026-02-04'), '4 Şub');
});
test('BIST sentences: only what the notice gives', () => {
  const [d, c, b] = C.items({ div: [{ c: 'A', d: '2027-02-18', pay: '2027-02-22', g: 0.05, part: '2. Taksit', firm: true }], cap: [{ c: 'B', k: 'rights', d: '2026-12-28', to: '2027-01-10', pct: 100 }, { c: 'D', k: 'bonus', d: '2027-01-04' }] });
  assert.equal(C.sentence(d, 5), 'temettüsüz işlem görmeye başlar · hisse başına brüt 0,05 TL (%1) · 2. taksit · ödeme 22 Şub');
  assert.match(C.sentence({ ...d, g: null, firm: false }), /başlar · 2\. taksit · ödeme 22 Şub · öneri: genel kurul henüz onaylamadı/);
  assert.equal(C.sentence(c), 'rüçhan hakkı kullanımı 28 Ara – 10 Oca · %100 bedelli'); assert.equal(C.sentence(b), 'bedelsiz pay alma hakkı başlar');
});
test('last year’s filing days: next window only', () => {
  const rep = [{ c: 'A', d: '2027-03-11', last: '2026-01-29' }, { c: 'B', d: '2027-03-11', last: '2026-03-04' }, { c: 'N', d: '2027-03-11', last: null }];
  assert.deepEqual(C.lastYear(rep, '2026-12-30', 30).map(x => x.c), ['A']);
});
