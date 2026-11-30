// Frontend smoke test for the built site (site/dist served at BASE_URL).
// Exits 1 on any failure; run by .github/workflows/tests.yml and research/release.sh.
const { chromium } = require('playwright');
const BASE = process.env.BASE_URL || 'http://127.0.0.1:8799';
const TABS = ['map', 'watch', 'nasdaq', 'explore', 'lab', 'smart', 'list', 'macro', 'factors', 'health'];
const failures = [];
const fail = msg => { failures.push(msg); console.log('FAIL', msg); };

(async () => {
  const b = await chromium.launch();
  for (const [name, vp] of [['desktop', { width: 1440, height: 900 }], ['phone', { width: 390, height: 844 }]]) {
    const ctx = await b.newContext({ viewport: vp });
    const p = await ctx.newPage();
    p.on('pageerror', e => fail(`${name}: page error ${e.message}`));
    await p.goto(BASE + '/');
    await p.waitForSelector('#t-map .map *', { timeout: 20000 });
    // Every top tab renders something and does not scroll sideways.
    for (const t of TABS) {
      await p.click(`#tabs button[data-tab="${t}"]`);
      await p.waitForTimeout(t === 'nasdaq' || t === 'macro' || t === 'factors' || t === 'lab' ? 2500 : 600);
      const sel = await p.getAttribute(`#tabs button[data-tab="${t}"]`, 'aria-selected');
      if (sel !== 'true') fail(`${name} ${t}: tab not selected`);
      const text = (await p.locator('#t-' + t).innerText()).trim();
      if (t !== 'watch' && text.length < 40) fail(`${name} ${t}: tab is empty`);
      if (/yüklenemedi/i.test(text)) fail(`${name} ${t}: data failed to load`);
      const w = await p.evaluate(() => document.documentElement.scrollWidth);
      if (w > vp.width) fail(`${name} ${t}: page scrolls sideways (${w}px)`);
    }
    // List tab has the full S&P 500 register.
    await p.click('#tabs button[data-tab="list"]');
    const rows = await p.locator('#t-list tbody tr').count();
    if (rows < 400) fail(`${name}: only ${rows} rows in the list`);
    // Company file from co/<SYMBOL>.json.
    await p.goto(BASE + '/#AAPL');
    await p.waitForTimeout(2500);
    const file = await p.locator('#file').innerText();
    if (!/AAPL|Apple/.test(file)) fail(`${name}: AAPL file did not open`);
    if (/yüklenemedi/i.test(file)) fail(`${name}: company file failed to load`);
    await ctx.close();
  }
  // A failed detail request must show a message, not break the page.
  const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, serviceWorkers: 'block' });
  const p = await ctx.newPage();
  p.on('pageerror', e => fail(`offline detail: page error ${e.message}`));
  await p.route('**/co/*.json', r => r.abort());
  await p.goto(BASE + '/#MSFT');
  await p.waitForTimeout(2500);
  if (!/yüklenemedi/.test(await p.locator('#file').innerText())) fail('failed detail request shows no message');
  await b.close();
  console.log(failures.length ? `${failures.length} failure(s)` : 'smoke test passed');
  process.exit(failures.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
