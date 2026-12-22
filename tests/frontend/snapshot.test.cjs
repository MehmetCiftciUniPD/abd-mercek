// Research snapshot (site/static/snapshot.js): figures from the file only, missing inputs left out.
const assert = require('node:assert');
require('../../site/static/snapshot.js');
const S = globalThis.Snapshot;

const med = { pe: 6, pb: 1.5 };

const d = {
  s: 'AAPL', sec: 'Technology', m: { sector: 'Technology' },
  score: { pe: 30, pb: 40, roic: 0.55, grossMargin: 0.46, roe: 1.5, fcfYield: 0.03, altmanZ: 5.2, targetUpside: 0.12, quality: 90, value: 60, momentum: 80 },
  price: { close: 195, hi52: 210, y1: 0.25, ytd: 0.1, y3: 0.8, beta: 1.2 },
  risk: { var95: 0.03, mdd3: -0.2 }, factors: {},
  confidence: { score: 88, reasons: ['KAP özetiyle karşılaştırılamadı'] },
};
const L = S.lines(d, med, { avgMove: 0.04 }), by = Object.fromEntries(L.map(l => [l.k, l]));
assert.equal(L.map(l => l.k).join(), 'quality,value,momentum,risk,agenda,trust');
const txt = l => l.items.map(x => `${x.t}=${x.v}`).join(' | ');
assert.equal(txt(by.quality), 'ROIC=%55,0 | Brüt marj=%46,0 | ROE=%150,0 | Sıra=90/100');
assert.equal(txt(by.value), 'F/K=30,0 | PD/DD=40,00 | FCF getirisi=%3,0 | Sıra=60/100');
assert.equal(by.value.items[0].s, 'sektör 6,0');
assert.equal(S.lines({ score: { roe: -0.2 } })[0].items[0].v, '−%20,0', 'a negative level keeps its sign');
assert.equal(S.lines(d)[1].items[0].s, '', 'no sector median, none shown');
assert.equal(txt(by.momentum), '1 yıl=+%25,0 | Yılbaşından beri=+%10,0 | 52 hafta zirvesinden=−%7,1 | Sıra=80/100');
assert.equal(by.momentum.items[2].c, 'down');
assert.equal(txt(by.risk), 'Günlük VaR %95=%3,00 | 3 yılda en büyük düşüş=−%20,0 | Beta (1 yıl)=1,20 | Altman Z=5,20');
assert.equal(txt(by.agenda), 'Analist hedefi=+%12,0 | Bilanço günü ortalama hareket=±%4,0');
assert.equal(txt(by.trust), 'Puan=88/100 | Not=KAP özetiyle karşılaştırılamadı');

// Short history is named as such; a passed statement day is not "next"; company-specific reasons come before the general one.
assert.deepEqual([by.momentum.items[2].t, by.risk.items[1].t], ['52 hafta zirvesinden', '3 yılda en büyük düşüş']);
const young = S.lines({ price: { close: 9, hi52: 10 }, risk: { mdd3: -0.1 } });
assert.deepEqual([young[2].items[0].t, young[3].items[0].t], ['Eldeki geçmişin zirvesinden', 'Eldeki geçmişte en büyük düşüş']);
assert.equal(S.nextEarnings({ price: { date: '2026-12-21' }, nextEarnings: ['2026-12-17'] }), null);
assert.equal(S.nextEarnings({ price: { date: '2026-12-21' }, nextEarnings: ['2026-12-17', '2027-03-18'] }), '2027-03-18');
const why = r => S.lines({ confidence: { score: 70, reasons: r } })[5].items[1].v;
assert.equal(why(['SEC verisi yok', 'varlıklar tutmuyor', 'eski dönem']), 'varlıklar tutmuyor; eski dönem'); assert.equal(why(['SEC verisi yok']), 'SEC verisi yok');
assert.equal(S.lines({ score: { roe: -0.0001 }, price: { beta: -0.4 } })[0].items[0].v, '%0,0', 'no sign on a rounded zero');

// Missing inputs: left out, never zero.
const bare = S.lines({ s: 'Y', sec: 'Tech', score: { pe: -3 }, price: {}, risk: {}, factors: {} }, med);
const bb = Object.fromEntries(bare.map(l => [l.k, l]));
assert.equal(bb.value.items.length, 0); assert.equal(bb.momentum.items.length, 0); assert.equal(bb.trust.items.length, 0);
assert.ok(!JSON.stringify(bare).includes('%0'), 'no zero stands in for a missing value');

// Markup: escaped, "veri yok" for an empty line, a link only to a tab that exists.
const h = S.html(S.lines({ ...d, confidence: { score: 50, reasons: ['<b>x</b>'] } }, med), ['ozet', 'skor']);
assert.ok(h.includes('&lt;b&gt;x&lt;/b&gt;') && !h.includes('<b>x</b>'));
assert.equal((h.match(/data-snap-tab=/g) || []).length, 2);
assert.ok(S.html(bare, []).includes('veri yok'));
assert.ok(h.includes('<b class="num">5,20</b>'), 'a number in the mono face');
assert.equal(S.html([], []), '');
assert.ok(/<\/span><span class="sr">; <\/span><span/.test(h), 'items split by a hidden pause for screen readers');
console.log('snapshot tests passed');
