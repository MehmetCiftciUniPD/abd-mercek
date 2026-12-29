// Research snapshot at the top of a company's Özet (ABD): six lines (quality, valuation, momentum, risk, agenda,
// data confidence), each a few figures the file already holds, with a link to the tab that explains them. Nothing is
// computed here; sector medians are the scorecard's, passed in by the page. A missing input leaves its figure out, and a line
// with no figure says so. Rankings (0-100) are the scorecard's percentile ranks: a position in today's list, not a
// forecast or a recommendation.
(function (root) {
  const fin = v => typeof v === 'number' && Number.isFinite(v);
  const nf = d => new Intl.NumberFormat('tr-TR', { minimumFractionDigits: d, maximumFractionDigits: d });
  const zero = (v, d) => Math.round(Math.abs(v) * 10 ** d) === 0;   // rounds to 0: written without a sign
  const num = (v, d = 1) => `${v < 0 && !zero(v, d) ? '−' : ''}${nf(d).format(Math.abs(v))}`;
  const signed = (v, d = 1) => `${zero(v, d) ? '' : v > 0 ? '+' : '−'}%${nf(d).format(Math.abs(v))}`;
  const level = (v, d = 1) => `${v < 0 && !zero(v, d) ? '−' : ''}%${nf(d).format(Math.abs(v))}`;   // a level, not a change: no plus sign
  const tone = v => (v > 0 ? 'up' : v < 0 ? 'down' : '');
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const day = s => (typeof s === 'string' && /^\d{4}-\d{2}-\d{2}/.test(s) ? s.slice(0, 10).split('-').reverse().join('.') : null);

  // The first announced statement day on or after the last close; Yahoo keeps the old day for a while after it passed.
  const nextEarnings = d => (d?.nextEarnings || []).find(x => day(x) && x.slice(0, 10) >= (d.price?.date || '')) || null;

  // One item: { t: label, v: value text, c?: tone class, h?: title, s?: quiet suffix }.
  const it = (t, v, c, h, sfx) => ({ t, v, c: c || '', h: h || '', s: sfx || '' });
  const rank = (d, k) => (fin(d?.score?.[k]) ? it('Sıra', `${Math.round(d.score[k])}/100`, '', 'Skor kartındaki yüzdelik sıra: bugünkü listede konum, öngörü değildir.') : null);

  // d: co/<SYM>.json; m: the sector's medians {pe, pb} in the company's own list; row: its list row (avgMove).
  function lines(d, m, row) {
    if (!d) return [];
    const sc = d.score || {}, p = d.price || {};
    const quality = [
      fin(sc.roic) && it('ROIC', level(sc.roic * 100)),
      fin(sc.grossMargin) && it('Brüt marj', level(sc.grossMargin * 100)),
      fin(sc.roe) && it('ROE', level(sc.roe * 100)),
      rank(d, 'quality'),
    ];
    const vs = (md, d) => (fin(md) ? `sektör ${num(md, d)}` : '');
    const value = [
      fin(sc.pe) && sc.pe > 0 && !(d.ttm?.operating < 0 && d.m?.sector !== 'Financials') && it('F/K', num(sc.pe), '', 'Sektör: şirketin kendi listesindeki (S&P 500 ya da Nasdaq) aynı sektörün ortancası.', vs(m?.pe)),
      fin(sc.pb) && sc.pb > 0 && it('PD/DD', num(sc.pb, 2), '', '', vs(m?.pb, 2)),
      fin(sc.fcfYield) && it('FCF getirisi', level(sc.fcfYield * 100)),
      rank(d, 'value'),
    ];
    const momentum = [
      fin(p.y1) && it('1 yıl', signed(p.y1 * 100), tone(p.y1)),
      fin(p.ytd) && it('Yılbaşından beri', signed(p.ytd * 100), tone(p.ytd)),
      fin(p.hi52) && fin(p.close) && p.hi52 > 0 && it(fin(p.y1) ? '52 hafta zirvesinden' : 'Eldeki geçmişin zirvesinden', signed((p.close / p.hi52 - 1) * 100), tone(p.close - p.hi52)),
      rank(d, 'momentum'),
    ];
    const r = d.risk || {};
    const risk = [
      fin(r.var95) && it('Günlük VaR %95', level(Math.abs(r.var95) * 100, 2), '', 'Yirmi günden birinde görülen günlük kayıp en az bu kadardır.'),
      fin(r.mdd3) && it(fin(p.y3) ? '3 yılda en büyük düşüş' : 'Eldeki geçmişte en büyük düşüş', signed(r.mdd3 * 100), 'down'),
      fin(p.beta) && it('Beta (1 yıl)', num(p.beta, 2)),
      fin(sc.altmanZ) && it('Altman Z', num(sc.altmanZ, 2)),
    ];
    const agenda = [
      nextEarnings(d) && it('Sonraki bilanço', day(nextEarnings(d))),
      d.fetched && it('Mali tablolar', day(d.fetched), '', 'Yahoo Finance mali tablolarının alındığı gün.'),
      fin(sc.targetUpside) && it('Analist hedefi', signed(sc.targetUpside * 100), tone(sc.targetUpside)),
      row && fin(row.avgMove) && it('Bilanço günü ortalama hareket', '±' + level(row.avgMove * 100), '', 'Son bilançolarda (en az dört, en çok sekiz), yönden bağımsız.'),
    ];
    const conf = d.confidence;
    // Company-specific reasons first; the note that no second source is set up only when it is the only one.
    const all = conf?.reasons || [], own = all.filter(x => !/SEC/.test(x)), reasons = own.length ? own : all;
    const trust = [
      conf && fin(conf.score) && it('Puan', `${conf.score}/100`, '', '', 'yatırım puanı değildir'),
      reasons.length && it('Not', reasons.join('; ')),
    ];
    const list = [
      ['quality', 'Kalite', quality, 'skor'], ['value', 'Değerleme', value, 'skor'], ['momentum', 'Momentum', momentum, 'faktor'],
      ['risk', 'Risk', risk, 'risk'], ['agenda', 'Takvim', agenda, 'bilanco'], ['trust', 'Veri güveni', trust, null],
    ];
    return list.map(([k, label, items, tab]) => ({ k, label, tab: tab || null, items: items.filter(Boolean) }));
  }

  // Markup. tabs: the tab keys the file has (a link only to a tab that exists). Items are split by a hidden "; " so a
  // screen reader pauses between them (they sit side by side on screen).
  function html(ls, tabs) {
    if (!ls || !ls.length) return '';
    const has = new Set(tabs || []);
    const row = l => {
      const body = l.items.length
        ? l.items.map(x => `<span${x.v.length > 30 ? ' class="long"' : ''}${x.h ? ` title="${esc(x.h)}"` : ''}><small>${esc(x.t)}</small> <b class="${/^[+−±\-%\d]/.test(x.v) ? 'num' : 'txt'}${x.c ? ' ' + x.c : ''}">${esc(x.v)}</b>${x.s ? ` <small>${esc(x.s)}</small>` : ''}</span>`).join('<span class="sr">; </span>')
        : '<span class="none">veri yok</span>';
      const go = l.tab && has.has(l.tab) ? `<button type="button" class="snap-go" data-snap-tab="${esc(l.tab)}" aria-label="${esc(l.label)}: ayrıntı sekmesi">Ayrıntı</button>` : '';
      return `<div class="snap-l" data-snap="${esc(l.k)}"><dt><span>${esc(l.label)}</span>${go}</dt><dd>${body}</dd></div>`;
    };
    return `<section class="snapshot" aria-labelledby="snapT"><h3 id="snapT">Araştırma özeti</h3><dl>${ls.map(row).join('')}</dl>`
      + '<p class="note">Dosyadaki rakamlar; sıralar bugünkü listede yüzdelik konumdur. Yatırım tavsiyesi değildir.</p></section>';
  }

  const api = { nextEarnings, lines, html };
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.Snapshot = api;
})(typeof window !== 'undefined' ? window : globalThis);
