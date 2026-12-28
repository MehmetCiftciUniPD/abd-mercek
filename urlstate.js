'use strict';
// The open company, its tab and the list's filters in the address, so a view can be sent as a link and survives a reload.
//   ?filtre=bb,ins&sektor=Savunma&gorunum=teknik&sira=-mo&ara=yatırım   #THYAO/skor
// Only names of filters, columns and companies go in; nothing personal (watch list, positions) is written.
(function () {
const enc = v => encodeURIComponent(v).replace(/%2C/g, ',');
// The query for `values` ({ key: string | array | '' }): empty ones are left out, parameters of others are kept.
function query(values, search) {
  const mine = Object.keys(values), other = [...new URLSearchParams(search || '')].filter(([k]) => !mine.includes(k));
  const parts = [...other, ...mine.map(k => [k, Array.isArray(values[k]) ? values[k].join(',') : values[k]])].filter(([k, v]) => v || !mine.includes(k));
  return parts.length ? '?' + parts.map(([k, v]) => `${encodeURIComponent(k)}=${enc(v)}`).join('&') : '';
}
const read = (search, key) => (new URLSearchParams(search || '').get(key) || '').slice(0, 2000);
const list = (search, key) => [...new Set(read(search, key).split(',').filter(Boolean))];
const sortText = (key, dir) => (dir < 0 ? '-' : '') + key;
const readSort = text => text ? { key: text.replace(/^-/, ''), dir: text[0] === '-' ? -1 : 1 } : null;
// "#THYAO/skor" <-> { code, tab }; "#/akis" is a page of the site, not a company.
const hash = (code, tab) => '#' + encodeURIComponent(code) + (tab ? '/' + tab : '');
function readHash(text) {
  const t = String(text || '').replace(/^#/, '');
  if (!t || t[0] === '/') return null;
  const [code, tab] = t.split('/');
  try { return { code: decodeURIComponent(code), tab: tab || '' }; } catch { return null; }
}
const api = { query, read, list, sortText, readSort, hash, readHash };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
globalThis.UrlState = api;
})();
