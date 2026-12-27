// "Veri ve yöntem" in the company file: where each block of the file comes from, as of when, and what it is not.
// The page passes the facts it has; a row without a named source is left out rather than guessed.
(function (root) {
  'use strict';
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  // 'YYYY-MM-DD' or an ISO time → '18.12.2026' (Istanbul for times); anything else is returned as given.
  function day(x) {
    if (!x) return '';
    const s = String(x);
    if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return s.split('-').reverse().join('.');
    const t = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(s) ? Date.parse(s) : NaN;
    if (!Number.isFinite(t)) return s;
    return new Date(t).toLocaleString('tr-TR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Istanbul' });
  }
  const safeUrl = u => /^https:\/\//.test(String(u || '')) ? String(u) : '';
  // items: [{ what, source, url?, asOf?, note? }]. Rows need `what` and `source`.
  function rows(items) {
    return (items || []).filter(x => x && x.what && x.source).map(x => ({ what: x.what, source: x.source, url: safeUrl(x.url), asOf: day(x.asOf), note: x.note || '' }));
  }
  function html(items, method) {
    const list = rows(items);
    if (!list.length) return '';
    const body = list.map(x => `<div><dt>${esc(x.what)}</dt><dd><span class="src">${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noreferrer">${esc(x.source)} ↗</a>` : esc(x.source)}</span>`
      + `${x.asOf ? ` <span class="num">${esc(x.asOf)}</span>` : ''}${x.note ? `<small>${esc(x.note)}</small>` : ''}</dd></div>`).join('');
    const m = safeUrl(method);
    return `<details class="prov"><summary>Veri ve yöntem <small>(${list.length} kalem)</small></summary><dl class="prov-l">${body}</dl>`
      + (m ? `<p class="note">Yöntem, sınırlar ve kaynak önceliği: <a href="${esc(m)}" target="_blank" rel="noreferrer">yöntem belgesi ↗</a>. Eksik değer boş kalır; eksik girdiden oran ya da skor çıkarılmaz.</p>` : '')
      + '</details>';
  }
  const api = { day, rows, html };
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.Provenance = api;
})(typeof window !== 'undefined' ? window : globalThis);
