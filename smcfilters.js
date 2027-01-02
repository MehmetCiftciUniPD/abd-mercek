'use strict';
// Smart money filters of the lists (the BIST site's smcfilters.js): the same signs in both directions, read from row.smc
// (research/smc.py, after the close). A break or a sweep is new for five sessions. Every rule needs its own field: a share
// without a reading is in no filter.
(function () {
const NEW = 5;
const fresh = x => !!x && Number.isFinite(x.n) && x.n >= 0 && x.n < NEW;
// The last break is new, points this way and the last close still stands beyond the broken level.
const broke = (s, dir, kind) => { const b = s?.last; return fresh(b) && b.dir === dir && b.held === true && (!kind || b.k === kind); };
const inZone = (s, field, dir) => Array.isArray(s?.[field]) && s[field].includes(dir);
const swept = (s, dir) => fresh(s?.sweep) && s.sweep.dir === dir;

// [key, name, help, rule of row.smc]
const SIDES = {
  up: [
    ['smcNewUp', 'Yeni yukarı kırılım', 'Son 5 seansta önceki tepeyi kapanışla aşan ve hâlâ üstünde olanlar.', s => broke(s, 1)],
    ['smcTurnUp', 'Yeni yukarı dönüş (CHoCH)', 'Son 5 seansta düşüş yapısını yukarı kıran ve hâlâ üstünde olanlar: dönüşün ilk işareti olabilir.', s => broke(s, 1, 'CHoCH')],
    ['smcBosUp', 'Yükselişin devamı (BOS)', 'Zaten yükseliş yapısındayken son 5 seansta bir tepeyi daha aşan ve hâlâ üstünde olanlar.', s => broke(s, 1, 'BOS')],
    ['smcSweepUp', 'Dip süpürmesi', 'Son 5 seansta önceki dibin altına sarkıp üstünde kapatanlar; dip o günden beri kırılmadı.', s => swept(s, 1)],
    ['smcObUp', 'Talep bölgesinde (emir bloğu)', 'Son kapanışı, yükselişi başlatan mumun aralığına geri dönenler.', s => inZone(s, 'ob', 1)],
    ['smcFvgUp', 'Yukarı değer boşluğunda (FVG)', 'Son kapanışı, hızlı yükselişte kalan fiyat boşluğunun içinde olanlar.', s => inZone(s, 'fvg', 1)],
    ['smcUp', 'Yükseliş yapısı', 'Son yapı kırılımı yukarı olanlar, ne zaman olduğuna bakılmaz.', s => s?.trend === 1],
    ['smcDisc', 'Ucuz yarıda (indirim bölgesi)', 'Son salınım aralığının ucuz yarısında olanlar.', s => s?.zone === 'discount'],
  ],
  down: [
    ['smcNewDn', 'Yeni aşağı kırılım', 'Son 5 seansta önceki dibin altında kapatan ve hâlâ altında olanlar.', s => broke(s, -1)],
    ['smcTurnDn', 'Yeni aşağı dönüş (CHoCH)', 'Son 5 seansta yükseliş yapısını aşağı kıran ve hâlâ altında olanlar: dönüşün ilk işareti olabilir.', s => broke(s, -1, 'CHoCH')],
    ['smcBosDn', 'Düşüşün devamı (BOS)', 'Zaten düşüş yapısındayken son 5 seansta bir dibi daha kıran ve hâlâ altında olanlar.', s => broke(s, -1, 'BOS')],
    ['smcSweepDn', 'Tepe süpürmesi', 'Son 5 seansta önceki tepeyi gün içinde aşıp altında kapatanlar; tepe o günden beri kırılmadı.', s => swept(s, -1)],
    ['smcObDn', 'Arz bölgesinde (emir bloğu)', 'Son kapanışı, düşüşü başlatan mumun aralığına geri dönenler.', s => inZone(s, 'ob', -1)],
    ['smcFvgDn', 'Aşağı değer boşluğunda (FVG)', 'Son kapanışı, hızlı düşüşte kalan fiyat boşluğunun içinde olanlar.', s => inZone(s, 'fvg', -1)],
    ['smcDn', 'Düşüş yapısı', 'Son yapı kırılımı aşağı olanlar, ne zaman olduğuna bakılmaz.', s => s?.trend === -1],
    ['smcPrem', 'Pahalı yarıda (premium bölge)', 'Son salınım aralığının pahalı yarısında olanlar.', s => s?.zone === 'premium'],
  ],
};
const TITLES = { up: 'Yukarı yönlü', down: 'Aşağı yönlü' };
const ALL = [...SIDES.up, ...SIDES.down];
const RULE = Object.fromEntries(ALL.map(x => [x[0], x[3]]));
const HELP = Object.fromEntries(ALL.map(x => [x[0], x[2]]));

const known = k => Object.hasOwn(RULE, k);
// Does this row pass the chosen filter? No choice passes every row.
const match = (k, r) => !known(k) || !!RULE[k](r.smc);
// The menu: [{ title, items: [{ k, label }] }], each name with how many of `rows` it finds.
const menu = rows => Object.keys(SIDES).map(side => ({ title: TITLES[side],
  items: SIDES[side].map(([k, name, , rule]) => ({ k, label: `${name} (${rows.filter(r => rule(r.smc)).length})` })) }));

// Which event the chosen filters are about: 'sweep' when a sweep is chosen without a break, 'break' for every other smart money
// filter, null without one. The list then shows that event's column with the newest on top.
const SWEEPS = ['smcSweepUp', 'smcSweepDn'], BREAKS = ['smcNewUp', 'smcTurnUp', 'smcBosUp', 'smcNewDn', 'smcTurnDn', 'smcBosDn'];
function event(keys) {
  const on = keys.filter(k => Object.hasOwn(HELP, k));
  return !on.length ? null : on.some(k => SWEEPS.includes(k)) && !on.some(k => BREAKS.includes(k)) ? 'sweep' : 'break';
}

// The list's column: "▲ CHoCH 2 seans önce", or "△ CHoCH 2 seans önce, geri döndü" when the close is back behind the level. `sort`: the day of the break (YYYY-MM-DD), newest first.
const age = n => !Number.isFinite(n) ? '' : n === 0 ? 'son seans' : `${n} seans önce`;
// `day`: writes a date, given when the reading is of an earlier close than the prices beside it; the age would then be wrong.
function cell(s, day) {
  const b = s?.last;
  if (!b) return null;
  const up = b.dir === 1, back = b.held === false;
  return { up, back, text: `${up ? back ? '△' : '▲' : back ? '▽' : '▼'} ${b.k}`, age: [day ? day(b.d) : age(b.n), back && 'geri döndü'].filter(Boolean).join(', '), sort: b.d || null,
    title: `${b.k === 'CHoCH' ? 'Yön değişimi' : 'Eğilimin devamı'}, ${up ? 'yukarı' : 'aşağı'}${day ? `; ${day(b.d)}` : Number.isFinite(b.n) ? b.n === 0 ? '; son seansta' : `; ${b.n} seans önce` : ''}${back ? '; fiyat kırılan seviyenin gerisine döndü' : ''}` };
}

// The same for the last sweep: "▲ Dip 2 seans önce" (a swept low), only while it is new. A sweep's day is not in the data: without
// `current` (the reading is of an earlier close than the prices beside it) no age is given.
function sweepCell(s, current = true) {
  const w = s?.sweep;
  if (!fresh(w)) return null;
  const up = w.dir === 1;
  return { up, back: false, text: up ? '▲ Dip' : '▼ Tepe', age: current ? age(w.n) : '', sort: -w.n,
    title: `${up ? 'Dip' : 'Tepe'} süpürmesi${!current ? '' : w.n === 0 ? '; son seansta' : `; ${w.n} seans önce`}` };
}

const api = { NEW, HELP, known, match, menu, event, cell, sweepCell };
if (typeof window !== 'undefined') window.SmcFilters = api;
if (typeof module !== 'undefined') module.exports = api;
})();
