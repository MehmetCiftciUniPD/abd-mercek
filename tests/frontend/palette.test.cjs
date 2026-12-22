// Command palette ranking (site/static/palette.js).
// The US page uses the same module and the same ranking rules (company, tab, action).
const assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const context = { module: { exports: {} }, Math, JSON, Number, Object, Array, String };
vm.createContext(context);
vm.runInContext(fs.readFileSync(require.resolve('../../site/static/palette.js'), 'utf8'), context);
const P = context.module.exports;
const ids = xs => xs.map(x => x.id).join(',');

const items = [
  { kind: 'co', id: 'THYAO', code: 'THYAO', label: 'Türk Hava Yolları' },
  { kind: 'co', id: 'THYAOX', code: 'THYAOX', label: 'Örnek Şirket' },
  { kind: 'co', id: 'ISCTR', code: 'ISCTR', label: 'İş Bankası (C)' },
  { kind: 'co', id: 'GARAN', code: 'GARAN', label: 'Garanti Bankası' },
  { kind: 'view', id: 'v:sectors', label: 'Sektörler', keys: 'ısı haritası heatmap' },
  { kind: 'cols', id: 'c:temettu', label: 'Temettü', keys: 'kâr payı sütun' },
  { kind: 'filter', id: 'f:bb', label: 'Geri alım yapanlar' },
  { kind: 'act', id: 'a:theme', label: 'Tema değiştir', keys: 'koyu açık' },
  { kind: 'page', id: 'm:abd', label: 'ABD Mercek', keys: 'sayfa' },
];
// Turkish folding: "is" finds İş, "turk" finds Türk.
assert.equal(P.fold('İŞ BANKASI'), 'is bankasi');
assert.equal(ids(P.rank(items, 'thyao')).split(',')[0], 'THYAO');            // exact code first
assert.equal(ids(P.rank(items, 'thy')), 'THYAO,THYAOX');                      // shorter code first
assert.equal(ids(P.rank(items, 'türk')), 'THYAO');
assert.equal(ids(P.rank(items, 'is bank')), 'ISCTR');                         // every word must match
assert.equal(ids(P.rank(items, 'banka')), 'GARAN,ISCTR');                     // word prefix, then A–Z
assert.equal(ids(P.rank(items, 'ısı')), 'v:sectors');                         // keywords
assert.equal(ids(P.rank(items, 'kar payi')), 'c:temettu');
assert.equal(ids(P.rank(items, 'zzz')), '');
// Empty query: views and commands, no companies.
assert.equal(ids(P.rank(items, '  ')), 'v:sectors,c:temettu,f:bb,a:theme,m:abd');
assert.equal(P.KINDS.page, 'Sayfa');
assert.equal(ids(P.rank(items, 'abd')), 'm:abd');
assert.equal(P.rank(items, 'a', 2).length, 2);
// Arrow keys wrap.
assert.equal(P.step(0, 3, -1), 2); assert.equal(P.step(2, 3, 1), 0); assert.equal(P.step(0, 0, 1), -1);
console.log('palette tests passed');
