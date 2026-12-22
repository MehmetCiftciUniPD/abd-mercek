// Research snapshot at the top of a company's Özet (ABD): six lines (quality, valuation, momentum, risk, agenda,
// data confidence), each a few figures the file already holds, with a link to the tab that explains them. Nothing is
// computed here but sector medians of the list's own P/E and P/B; a missing input leaves its figure out, and a line
// with no figure says so. Rankings (0-100) are the scorecard's percentile ranks: a position in today's list, not a
// forecast or a recommendation.
(function (root) {
  const fin = v => typeof v === 'number' && Number.isFinite(v);
  const nf = d => new Intl.NumberFormat('tr-TR', { minimumFractionDigits: d, maximumFractionDigits: d });
  const num = (v, d = 1) => nf(d).format(v);
  const signed = (v, d = 1) => `${v > 0 ? '+' : v < 0 ? '−' : ''}%${nf(d).format(Math.abs(v))}`;
  const tone = v => (v > 0 ? 'up' : v < 0 ? 'down' : '');
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const day = s => (typeof s === 'string' && /^\d{4}-\d{2}-\d{2}/.test(s) ? s.slice(0, 10).split('-').reverse().join('.') : null);

  // Median of positive, finite values; null with fewer than `min` of them.
  function median(values, min = 5) {
    const v = values.filter(x => fin(x) && x > 0).sort((a, b) => a - b);
    if (v.length < min) return null;
    const m = v.length >> 1;
    return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
  }

  // Sector medians of P/E and P/B over the list (positive values only: a loss-maker's P/E is not a multiple).
  function sectorMedians(rows) {
    const by = new Map();
    for (const r of rows || []) {
      if (!r || !r.sec) continue;
      if (!by.has(r.sec)) by.set(r.sec, { pe: [], pb: [] });
      by.get(r.sec).pe.push(r.pe); by.get(r.sec).pb.push(r.pb);
    }
    const out = new Map();
    for (const [s, x] of by) out.set(s, { pe: median(x.pe), pb: median(x.pb), n: x.pe.length });
    return out;
  }

  // One item: { t: label, v: value text, c?: tone class, h?: title, s?: quiet suffix }.
  const it = (t, v, c, h, sfx) => ({ t, v, c: c || '', h: h || '', s: sfx || '' });
  const rank = (d, k) => (fin(d?.score?.[k]) ? it('Sıra', `${Math.round(d.score[k])}/100`, '', 'Skor kartındaki yüzdelik sıra: bugünkü listede konum, öngörü değildir.') : null);

  function lines(d, med) {
    if (!d) return [];
    const sc = d.score || {}, p = d.price || {}, f = d.factors || {}, m = med && d.m ? med.get(d.m.sector) : null;
    const quality = [
      fin(sc.roic) && it('ROIC', signed(sc.roic * 100)),
      fin(sc.grossMargin) && it('Brüt marj', signed(sc.grossMargin * 100)),
      fin(sc.roe) && it('ROE', signed(sc.roe * 100)),
      rank(d, 'quality'),
    ];
    const vs = md => (fin(md) ? `sektör ${num(md)}` : '');
    const value = [
      fin(sc.pe) && sc.pe > 0 && it('F/K', num(sc.pe), '', 'Sektör: listedeki aynı sektör şirketlerinin pozitif F/K medyanı (en az 5 şirket).', vs(m?.pe)),
      fin(sc.pb) && sc.pb > 0 && it('PD/DD', num(sc.pb, 2), '', '', vs(m?.pb)),
      fin(sc.fcfYield) && it('FCF getirisi', signed(sc.fcfYield * 100)),
      rank(d, 'value'),
    ];
    const momentum = [
      fin(p.y1) && it('1 yıl', signed(p.y1 * 100), tone(p.y1)),
      fin(p.ytd) && it('Yılbaşından beri', signed(p.ytd * 100), tone(p.ytd)),
      fin(p.hi52) && fin(p.close) && p.hi52 > 0 && it('52 hafta zirvesinden', signed((p.close / p.hi52 - 1) * 100), tone(p.close - p.hi52)),
      rank(d, 'momentum'),
    ];
    const r = d.risk || {};
    const risk = [
      fin(r.var95) && it('Günlük VaR %95', signed(r.var95 * 100, 2)),
      fin(r.mdd3) && it('3 yılda en büyük düşüş', signed(r.mdd3 * 100), 'down'),
      fin(p.beta) && it('Beta (1 yıl)', num(p.beta, 2)),
      fin(sc.altmanZ) && it('Altman Z', num(sc.altmanZ, 2)),
    ];
    const ev = Array.isArray(d.earnings) && d.earnings[0];
    const agenda = [
      d.nextEarnings && d.nextEarnings[0] && it('Sonraki bilanço', day(d.nextEarnings[0]) || String(d.nextEarnings[0])),
      d.fetched && it('Mali tablolar', day(d.fetched), '', 'Yahoo Finance mali tablolarının alındığı gün.'),
      fin(sc.targetUpside) && it('Analist hedefi', signed(sc.targetUpside * 100), tone(sc.targetUpside)),
      ev && fin(ev.avgMove) && it('Bilanço günü ortalama hareket', signed(ev.avgMove * 100, 1)),
    ];
    const conf = d.confidence;
    const trust = [
      conf && fin(conf.score) && it('Puan', `${conf.score}/100`, '', '', 'Veri güveni; yatırım puanı değildir.'),
      conf && conf.reasons && conf.reasons.length && it('Not', conf.reasons[0]),
    ];
    const list = [
      ['quality', 'Kalite', quality, 'skor'], ['value', 'Değerleme', value, 'skor'], ['momentum', 'Momentum', momentum, 'faktor'],
      ['risk', 'Risk', risk, 'risk'], ['agenda', 'Takvim', agenda, 'ozet'], ['trust', 'Veri güveni', trust, 'skor'],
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
        ? l.items.map(x => `<span${x.h ? ` title="${esc(x.h)}"` : ''}><small>${esc(x.t)}</small> <b class="${/^[+−\-%\d]/.test(x.v) ? 'num' : 'txt'}${x.c ? ' ' + x.c : ''}">${esc(x.v)}</b>${x.s ? ` <small>${esc(x.s)}</small>` : ''}</span>`).join('<span class="sr">; </span>')
        : '<span class="none">veri yok</span>';
      const go = l.tab && has.has(l.tab) ? `<button type="button" class="snap-go" data-snap-tab="${esc(l.tab)}" aria-label="${esc(l.label)}: ayrıntı sekmesi">Ayrıntı</button>` : '';
      return `<div class="snap-l" data-snap="${esc(l.k)}"><dt><span>${esc(l.label)}</span>${go}</dt><dd>${body}</dd></div>`;
    };
    return `<section class="snapshot" aria-labelledby="snapT"><h3 id="snapT">Araştırma özeti</h3><dl>${ls.map(row).join('')}</dl>`
      + '<p class="note">Dosyadaki rakamlar; sıralar bugünkü listede yüzdelik konumdur. Yatırım tavsiyesi değildir.</p></section>';
  }

  const api = { median, sectorMedians, lines, html };
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.Snapshot = api;
})(typeof window !== 'undefined' ? window : globalThis);
