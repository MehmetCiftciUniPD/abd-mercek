'use strict';
// Long table, built as it is read: the first rows at once, the rest when the reader comes near them. A spacer below the
// built rows keeps the full height, so the scroll bar is right from the start. Rows are only ever appended, in order.
(function () {
// Rows to add so that the built part reaches `limit` (px): at least a chunk, at most what is left; 0 when it does already.
function need(top, limit, rowH, left, chunk) {
  if (left <= 0 || top > limit) return 0;
  return Math.min(left, Math.max(chunk, Math.ceil((limit - top) / Math.max(1, rowH)) + 1));
}
// opts: { box (scrolls on wide screens), table, count, add(from, to), first, chunk, ahead (px) }
function mount(opts) {
  const { box, table, count, add } = opts, first = opts.first || 60, chunk = opts.chunk || 40, ahead = opts.ahead || 1200;
  const body = table.tBodies[0];
  let at = 0, rowH = 40, frame = 0, live = true;
  table.setAttribute('aria-rowcount', count + 1);
  const foot = document.createElement('tfoot'), cell = document.createElement('td');
  foot.setAttribute('aria-hidden', 'true');
  cell.colSpan = 99;
  cell.style.cssText = 'padding:0;border:0'; foot.style.overflowAnchor = 'none';   // else the browser holds on to the spacer and the list runs away
  foot.append(document.createElement('tr')); foot.rows[0].append(cell); foot.rows[0].style.cssText = 'cursor:default;background:none';
  const put = n => {
    if (n <= 0) return;
    add(at, at + n); at += n;
    if (at >= count) { stop(); foot.remove(); return; }
    if (!foot.isConnected) table.append(foot);
    const h = body.offsetHeight; if (h) rowH = h / at;   // hidden page: the estimate stays
    cell.style.height = `${Math.round((count - at) * rowH)}px`;
  };
  const fill = () => {
    frame = 0;
    for (let pass = 0; live && pass < 20 && table.isConnected && box.offsetHeight; pass++) {
      const own = box.scrollHeight > box.clientHeight + 1 ? box.getBoundingClientRect().bottom : Infinity;
      const n = need(foot.getBoundingClientRect().top, Math.min(innerHeight, own) + ahead, rowH, count - at, chunk);
      if (!n) return;
      put(n);
    }
  };
  const wake = () => { if (live && !frame) frame = requestAnimationFrame(fill); };
  const seen = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(wake) : null;   // also when a hidden page opens
  function stop() {
    if (!live) return;
    live = false; removeEventListener('scroll', wake, true); removeEventListener('resize', wake); seen?.disconnect();
  }
  put(Math.min(first, count));
  if (live) { addEventListener('scroll', wake, { capture: true, passive: true }); addEventListener('resize', wake); seen?.observe(box); }
  // ensure(i): builds up to row i (keyboard End, a jump to a company); stop(): before the table is replaced.
  return { ensure: i => { if (i >= at && i < count) put(Math.min(count - at, i - at + chunk)); }, built: () => at, fill, stop };
}
const api = { need, mount };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
globalThis.LazyList = api;
})();
