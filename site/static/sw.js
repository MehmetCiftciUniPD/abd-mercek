// Offline shell: the page opens without a connection; data is always fetched
// fresh first and falls back to the last copy only when offline.
const CACHE = 'abd-mercek-v35';
self.addEventListener('install', e => { self.skipWaiting(); e.waitUntil(caches.open(CACHE).then(c => c.addAll(['./', './index.html', './icon-192.png']))); });
self.addEventListener('activate', e => e.waitUntil(caches.keys()
  .then(ks => Promise.all(ks.filter(k => k.startsWith('abd-mercek-') && k !== CACHE).map(k => caches.delete(k))))   // the BIST site shares this origin: only our own old copies
  .then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  // The page is one file whatever its filters (?filtre=…): one copy, found offline with any query.
  const key = e.request.mode === 'navigate' ? url.origin + url.pathname : e.request;
  e.respondWith(fetch(e.request).then(res => {
    if (res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(key, copy)); }
    return res;
  }).catch(() => caches.match(key)));
});
