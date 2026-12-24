// Command palette (Ctrl+K / ⌘K): one box to open a company, a view, a column view, a filter or an action.
// Ranking is plain and predictable: exact code, code prefix, word prefix in the name, then substring.
(function (root) {
  'use strict';
  const MAP = { 'ı': 'i', 'İ': 'i', 'ş': 's', 'Ş': 's', 'ğ': 'g', 'Ğ': 'g', 'ü': 'u', 'Ü': 'u', 'ö': 'o', 'Ö': 'o', 'ç': 'c', 'Ç': 'c', 'â': 'a', 'î': 'i', 'û': 'u' };
  const fold = s => String(s || '').replace(/[ıİşŞğĞüÜöÖçÇâîû]/g, c => MAP[c]).toLowerCase();
  const KINDS = { co: 'Şirket', view: 'Bölüm', cols: 'Sütun görünümü', filter: 'Filtre', act: 'Komut', page: 'Sayfa' };
  const KIND_ORDER = { co: 0, view: 1, cols: 2, filter: 3, act: 4, page: 5 };

  // Score of one item for a folded query; 0 = no match. Items: { kind, id, label, hint?, code?, keys? }.
  function score(item, q) {
    if (!q) return 0;
    const code = fold(item.code), label = fold(item.label), keys = fold(item.keys);
    if (code && code === q) return 100;
    if (code && code.startsWith(q)) return 80 - Math.min(10, code.length - q.length);
    if (label.startsWith(q)) return 60;
    if (label.split(/[\s/().,-]+/).some(w => w.startsWith(q))) return 50;
    if (keys && keys.split(/\s+/).some(w => w.startsWith(q))) return 40;
    if (label.includes(q)) return 30;
    if (keys && keys.includes(q)) return 20;
    return 0;
  }
  // Ranked matches, at most `limit`; an empty query lists the non-company items (views, commands) in their order.
  function rank(items, query, limit = 12) {
    const q = fold(query).trim();
    if (!q) return items.filter(x => x.kind !== 'co').slice(0, limit);
    const words = q.split(/\s+/);
    const scored = [];
    for (const it of items) {
      let s = score(it, q);
      if (!s && words.length > 1) {   // every word must match somewhere
        const parts = words.map(w => score(it, w));
        if (parts.every(Boolean)) s = Math.min(...parts) - 5;
      }
      if (s) scored.push([s, it]);
    }
    scored.sort((a, b) => b[0] - a[0] || KIND_ORDER[a[1].kind] - KIND_ORDER[b[1].kind] || String(a[1].label).localeCompare(String(b[1].label), 'tr'));
    return scored.slice(0, limit).map(x => x[1]);
  }
  // Next active index for arrow keys (wraps); -1 when the list is empty.
  function step(i, n, dir) { return n ? (i + dir + n) % n : -1; }

  const api = { fold, KINDS, score, rank, step };
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.Palette = api;
})(typeof window !== 'undefined' ? window : globalThis);
