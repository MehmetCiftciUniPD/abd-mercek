// Frontend smoke test for the built site (site/dist served at BASE_URL).
// Exits 1 on any failure; run by .github/workflows/tests.yml and research/release.sh.
const { chromium } = require('playwright');
const BASE = process.env.BASE_URL || 'http://127.0.0.1:8799';
const TABS = ['map', 'watch', 'nasdaq', 'explore', 'lab', 'smart', 'list', 'cmp', 'macro', 'factors', 'health'];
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
    // All ten sections are visible without scrolling the menu (on a phone only one of them used to be).
    const cut = await p.evaluate(() => [...document.querySelectorAll('#tabs button')].filter(x => { const r = x.getBoundingClientRect(), n = document.getElementById('tabs').getBoundingClientRect(); return r.right > Math.min(innerWidth, n.right) + 1 || r.left < n.left - 1; }).map(x => x.textContent));
    if (cut.length) fail(`${name}: menu cuts ${cut.join(', ')}`);
    // A pressed button says so on the first draw (aria-pressed was written empty).
    const pr = await p.evaluate(() => [...document.querySelectorAll('[aria-pressed]')].map(x => x.getAttribute('aria-pressed')));
    if (pr.some(v => v !== 'true' && v !== 'false') || !pr.includes('true')) fail(`${name}: aria-pressed values ${[...new Set(pr)].join('|')}`);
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
    await p.route(/s3\.tradingview\.com\/external-embedding\//, r => r.fulfill({ contentType: 'text/javascript',
      body: "(function(){var s=document.currentScript,f=document.createElement('iframe');f.src='https://www.tradingview-widget.com/embed-widget/advanced-chart/#'+encodeURIComponent(s.textContent);s.parentNode.querySelector('.tradingview-widget-container__widget').appendChild(f);})();" }));
    await p.route(/tradingview-widget\.com/, r => r.fulfill({ contentType: 'text/html', body: '<!doctype html><title>tv</title>' }));
    await p.goto(BASE + '/#AAPL');
    await p.waitForTimeout(2500);
    const file = await p.locator('#file').innerText();
    if (!/AAPL|Apple/.test(file)) fail(`${name}: AAPL file did not open`);
    if (/yüklenemedi/i.test(file)) fail(`${name}: company file failed to load`);
    // TradingView chart loads by itself when it scrolls into view (a stand-in for the embed script, routed before the
    // company file opened, keeps the test offline); daily candles over five years.
    await p.locator('#tvbox').scrollIntoViewIfNeeded();
    try {
      await p.waitForSelector('#tvbox iframe', { timeout: 10000 });
      const cfg = JSON.parse(decodeURIComponent((await p.locator('#tvbox iframe').getAttribute('src')).split('#')[1]));
      if (cfg.symbol !== 'AAPL' || cfg.hide_side_toolbar !== false || cfg.range !== '60M') fail(`${name}: TradingView settings ${JSON.stringify(cfg).slice(0, 80)}`);
      const tb = await p.locator('#tvbox .tvchart').boundingBox();
      if (!tb || tb.height < 300) fail(`${name}: TradingView chart too small`);
      const w = await p.evaluate(() => document.documentElement.scrollWidth);
      if (w > vp.width) fail(`${name}: TradingView chart scrolls sideways (${w}px)`);
    } catch (e) { fail(`${name}: TradingView chart did not open (${e.message.split('\n')[0]})`); }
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
  await p.unroute('**/co/*.json');
  // TradingView blocked (as by an ad blocker): a message and a link out
  await p.route(/tradingview/, r => r.abort());
  await p.reload();
  await p.waitForTimeout(2500);
  await p.locator('#tvbox').scrollIntoViewIfNeeded();
  try { await p.waitForFunction(() => /TradingView grafiği yüklenemedi/.test(document.querySelector('#tvbox').innerText), null, { timeout: 10000 }); }
  catch (e) { fail('blocked TradingView shows no message'); }
  if ((await p.locator('#tvbox a').getAttribute('href') || '') !== 'https://www.tradingview.com/chart/?symbol=MSFT') fail('blocked TradingView: no link out');
  await ctx.close();
  // Accessibility (axe-core): every tab and a company file, desktop (light) and phone (dark).
  // Serious and critical violations fail; moderate and minor ones are printed. Skipped when axe-core is absent.
  let axeSrc = null;
  try { axeSrc = require('fs').readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8'); } catch (e) { console.log('axe-core not installed: accessibility check skipped'); }
  if (axeSrc) {
    for (const [name, vp, scheme] of [['desktop', { width: 1440, height: 900 }, 'light'], ['phone', { width: 390, height: 844 }, 'dark']]) {
      const page = await b.newPage({ viewport: vp, colorScheme: scheme });
      const check = async label => {
        await page.addScriptTag({ content: axeSrc });
        const found = await page.evaluate(async () => (await axe.run(document, { resultTypes: ['violations'] })).violations.map(x => [x.impact, x.id, x.nodes.length]));
        for (const [impact, id, n] of found) {
          if (impact === 'serious' || impact === 'critical') fail(`axe ${name} ${label}: ${impact} ${id} (${n})`);
          else console.log(`axe note ${name} ${label}: ${impact} ${id} (${n})`);
        }
      };
      await page.goto(BASE + '/');
      await page.waitForSelector('#t-map .map *', { timeout: 20000 });
      for (const t of TABS) {
        await page.click(`#tabs button[data-tab="${t}"]`);
        await page.waitForTimeout(t === 'nasdaq' || t === 'macro' || t === 'factors' || t === 'lab' ? 2500 : 800);
        await check(t);
      }
      await page.goto(BASE + '/#MSFT');
      await page.waitForTimeout(2500);
      await check('#MSFT');
      await page.close();
    }
  }
  await b.close();
  console.log(failures.length ? `${failures.length} failure(s)` : 'smoke test passed');
  process.exit(failures.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
