// Frontend smoke test for the built site (site/dist served at BASE_URL).
// Exits 1 on any failure; run by .github/workflows/tests.yml and research/release.sh.
const { chromium } = require('playwright');
const BASE = process.env.BASE_URL || 'http://127.0.0.1:8799';
const TABS = ['map', 'watch', 'nasdaq', 'cal', 'explore', 'lab', 'smart', 'list', 'cmp', 'macro', 'factors', 'health'];
const failures = [];
const fail = msg => { failures.push(msg); console.log('FAIL', msg); };

const RAW = /(^|\s)(null|undefined|NaN|\[object)(\s|$)/m;   // values that never belong on the page
(async () => {
  const b = await chromium.launch();
  // The whole menu fits at common widths (at 1600 and 1920 px the last two sections used to be cut).
  {
    const p = await b.newPage();
    await p.goto(BASE + '/'); await p.waitForSelector('#t-map .map *', { timeout: 20000 });
    for (const w of [320, 360, 641, 768, 1024, 1240, 1241, 1366, 1600, 1920]) {
      await p.setViewportSize({ width: w, height: 800 }); await p.waitForTimeout(100);
      const out = await p.evaluate(() => { const n = document.getElementById('tabs').getBoundingClientRect(); return [...document.querySelectorAll('#tabs button')].filter(x => x.getBoundingClientRect().right > Math.min(n.right, innerWidth) + 1 || x.scrollWidth > x.clientWidth + 1).map(x => x.textContent); });
      if (out.length) fail(`${w} px: menu cuts ${out.join(', ')}`);
    }
    await p.close();
  }
  for (const [name, vp] of [['desktop', { width: 1440, height: 900 }], ['phone', { width: 390, height: 844 }]]) {
    const ctx = await b.newContext({ viewport: vp });
    const p = await ctx.newPage();
    p.on('pageerror', e => fail(`${name}: page error ${e.message}`));
    await p.goto(BASE + '/');
    await p.waitForSelector('#t-map .map *', { timeout: 20000 });
    // All sections are visible without scrolling the menu (on a phone only one of them used to be).
    const cut = await p.evaluate(() => [...document.querySelectorAll('#tabs button:not([hidden])')].filter(x => { const r = x.getBoundingClientRect(), n = document.getElementById('tabs').getBoundingClientRect(); return r.right > Math.min(innerWidth, n.right) + 1 || r.left < n.left - 1; }).map(x => x.textContent));
    if (cut.length) fail(`${name}: menu cuts ${cut.join(', ')}`);
    // A pressed button says so on the first draw (aria-pressed was written empty).
    const pr = await p.evaluate(() => [...document.querySelectorAll('[aria-pressed]')].map(x => x.getAttribute('aria-pressed')));
    if (pr.some(v => v !== 'true' && v !== 'false') || !pr.includes('true')) fail(`${name}: aria-pressed values ${[...new Set(pr)].join('|')}`);
    // Every top tab renders something and does not scroll sideways.
    for (const t of TABS) {
      if (!(await p.isVisible(`#tabs button[data-tab="${t}"]`))) { if (t !== 'smart') fail(`${name}: no ${t} in the menu`); continue; }   // hidden until the SEC files exist
      await p.click(`#tabs button[data-tab="${t}"]`);
      await p.waitForTimeout(t === 'nasdaq' || t === 'macro' || t === 'factors' || t === 'lab' ? 2500 : 600);
      const sel = await p.getAttribute(`#tabs button[data-tab="${t}"]`, 'aria-selected');
      if (sel !== 'true') fail(`${name} ${t}: tab not selected`);
      const text = (await p.locator('#t-' + t).innerText()).trim();
      if (t !== 'watch' && text.length < 40) fail(`${name} ${t}: tab is empty`);
      if (/yüklenemedi/i.test(text)) fail(`${name} ${t}: data failed to load`);
      if (RAW.test(text)) fail(`${name} ${t}: raw value in the text: ${text.match(RAW)[0].trim()}`);
      const w = await p.evaluate(() => document.documentElement.scrollWidth);
      if (w > vp.width) fail(`${name} ${t}: page scrolls sideways (${w}px)`);
    }
    // The menu has no section alone on its last row (eleven sections used to wrap as ten and one).
    const last = await p.evaluate(() => { const t = [...document.querySelectorAll('#tabs button:not([hidden])')].map(x => Math.round(x.getBoundingClientRect().top)); return [new Set(t).size, t.filter(y => y === Math.max(...t)).length]; });
    if (last[0] > 1 && last[1] < 3) fail(`${name}: ${last[1]} section(s) alone on the last menu row`);
    // Karşılaştır: a company added while another tab is open shows when the tab opens again; only signed changes are coloured.
    const shown = () => p.locator('#t-cmp thead th button').allInnerTexts();
    await p.click('#tabs button[data-tab="cmp"]');
    await p.locator('#t-cmp .chip', { hasText: 'AAPL' }).first().click();
    await p.click('#tabs button[data-tab="map"]');
    await p.goto(BASE + '/#MSFT');
    await p.locator('#file button', { hasText: 'Karşılaştır' }).click();
    await p.click('#file .close');
    await p.waitForSelector('#file', { state: 'hidden' });
    await p.click('#tabs button[data-tab="cmp"]');
    // The address differs from the one before (?sekme=), so the link above loaded the page anew: wait for the table.
    await p.waitForFunction(() => document.querySelectorAll('#t-cmp thead th button').length === 2, null, { timeout: 10000 }).catch(() => {});
    if ((await shown()).join() !== 'AAPL,MSFT') fail(`${name}: comparison shows ${(await shown()).join() || 'nothing'}`);
    const red = await p.evaluate(() => [...document.querySelectorAll('#t-cmp tbody tr')].filter(tr => tr.querySelector('.neg, .pos')).map(tr => tr.cells[0].firstChild.textContent.trim()).filter(t => /borç|Altman|F\/K|ROE|marj/.test(t)));
    if (red.length) fail(`${name}: comparison colours levels: ${red.join(', ')}`);
    // Command palette: every section is in it, each result does something, Escape closes only the palette.
    await p.keyboard.press('Control+k');
    const pal = await p.locator('#palList li').allInnerTexts(), menu = await p.locator('#tabs button:not([hidden])').allInnerTexts();
    const absent = menu.filter(t => !pal.some(x => x.startsWith(t.trim())));
    if (absent.length) fail(`${name}: palette misses ${absent.join(', ')}`);
    await p.fill('#palQ', 'nvda'); await p.keyboard.press('Enter');
    await p.waitForSelector('#file .snapshot', { timeout: 10000 });
    const snap = await p.locator('#file .snapshot').innerText();
    if (!/NVDA/.test(await p.locator('#file').innerText()) || /(ROIC|ROE|marj|VaR %95|FCF getirisi)\s*\+/.test(snap)) fail(`${name}: research snapshot ${snap.slice(0, 120)}`);
    await p.waitForTimeout(500);   // the file slides in
    const over = await p.evaluate(() => [...document.querySelectorAll('#file .snap-l dd > span')].filter(x => x.getBoundingClientRect().right > innerWidth).length);
    if (over) fail(`${name}: ${over} snapshot figure(s) cut at the edge`);
    await p.keyboard.press('Control+k'); await p.keyboard.press('Escape');
    if (await p.locator('#pal').isVisible() || !(await p.locator('#file').isVisible())) fail(`${name}: Escape in the palette closed the company file`);
    await p.keyboard.press('Control+k'); await p.fill('#palQ', 'makro'); await p.keyboard.press('Enter');
    await p.waitForTimeout(500);
    if (await p.locator('#file').isVisible() || !(await p.locator('#t-macro').isVisible())) fail(`${name}: palette did not open Makro over a company file`);
    // List tab has the full S&P 500 register.
    await p.click('#tabs button[data-tab="list"]');
    const built = await p.locator('#t-list tbody tr').count();   // rows are built as the reader reaches them (lazylist.js)
    if (built > 250) fail(`${name}: ${built} rows built at once`);
    await p.evaluate(() => { const r = document.getElementById('register'); r.scrollTo(0, 1e6); document.scrollingElement.scrollTo({ top: 1e6, behavior: 'instant' }); });
    await p.waitForTimeout(500);
    const rows = await p.locator('#t-list tbody tr').count();
    if (rows < 400) fail(`${name}: only ${rows} rows in the list`);
    // The browser's back button closes the company file and stays on the site; the ✕ leaves no extra step behind.
    await p.evaluate(() => document.scrollingElement.scrollTo({ top: 0, behavior: 'instant' }));
    const depth = () => p.evaluate(() => history.length);
    if (await p.isVisible('#find')) await p.fill('#find', 'MSFT');   // seen before, so drawn at once: the same Enter once pressed its ✕
    else { await p.keyboard.press('Control+k'); await p.fill('#palQ', 'msft'); }
    await p.waitForTimeout(300); await p.keyboard.press('Enter');
    await p.waitForSelector('#file .close');
    const opened = await depth();
    await p.goBack(); await p.waitForTimeout(500);
    if (await p.locator('#file').isVisible() || !p.url().startsWith(BASE)) fail(`${name}: back did not close the company file (${p.url()})`);
    await p.goForward(); await p.waitForSelector('#file .close');
    await p.click('#file .close'); await p.waitForTimeout(500);
    if (/#/.test(p.url()) || await depth() !== opened) fail(`${name}: closing the file left the address at ${p.url()}`);
    // Company file from co/<SYMBOL>.json.
    await p.route(/s3\.tradingview\.com\/external-embedding\//, r => r.fulfill({ contentType: 'text/javascript',
      body: "(function(){var s=document.currentScript,f=document.createElement('iframe');f.src='https://www.tradingview-widget.com/embed-widget/advanced-chart/#'+encodeURIComponent(s.textContent);s.parentNode.querySelector('.tradingview-widget-container__widget').appendChild(f);})();" }));
    await p.route(/tradingview-widget\.com/, r => r.fulfill({ contentType: 'text/html', body: '<!doctype html><title>tv</title>' }));
    await p.goto(BASE + '/#AAPL');
    await p.waitForTimeout(2500);
    const file = await p.locator('#file').innerText();
    if (!/AAPL|Apple/.test(file)) fail(`${name}: AAPL file did not open`);
    if (/yüklenemedi/i.test(file)) fail(`${name}: company file failed to load`);
    for (const t of await p.locator('#file [role=tab]').all()) {   // a skipped part must not show as the word "null"
      await t.click(); await p.waitForTimeout(150);
      const x = (await p.locator('#fpanel').innerText()).match(RAW);
      if (x) fail(`${name}: company tab ${await t.innerText()} shows ${x[0].trim()}`);
    }
    await p.locator('#file [role=tab]').first().click();
    // TradingView chart loads by itself when it scrolls into view (a stand-in for the embed script, routed before the
    // company file opened, keeps the test offline); daily candles over one year.
    await p.locator('#tvbox').scrollIntoViewIfNeeded();
    try {
      await p.waitForSelector('#tvbox iframe', { timeout: 10000 });
      const cfg = JSON.parse(decodeURIComponent((await p.locator('#tvbox iframe').getAttribute('src')).split('#')[1]));
      if (cfg.symbol !== 'AAPL' || cfg.hide_side_toolbar !== false || cfg.range !== '12M') fail(`${name}: TradingView settings ${JSON.stringify(cfg).slice(0, 80)}`);
      const tb = await p.locator('#tvbox .tvchart').boundingBox();
      if (!tb || tb.height < 300) fail(`${name}: TradingView chart too small`);
      const w = await p.evaluate(() => document.documentElement.scrollWidth);
      if (w > vp.width) fail(`${name}: TradingView chart scrolls sideways (${w}px)`);
    } catch (e) { fail(`${name}: TradingView chart did not open (${e.message.split('\n')[0]})`); }
    await ctx.close();
  }
  // Smart money menu (smcfilters.js): every sign's count equals the list it opens, on both lists; a link opens with it.
  // Without a reading in the data there is no menu.
  if (!(await (await fetch(BASE + '/data.json')).json()).meta.smcAsOf) console.log('smart money: no reading in the data, not checked');
  else {
    const p = await b.newPage({ serviceWorkers: 'block' });
    p.on('pageerror', e => fail(`smart money: page error ${e.message}`));
    await p.goto(BASE + '/?sekme=liste&yapi=smcNewUp&gorunum=smart');
    await p.waitForFunction(() => document.querySelectorAll('#smc option').length === 17, null, { timeout: 15000 }).catch(() => fail('smart money: menu not filled'));
    const first = () => p.evaluate(() => { const h = [...document.querySelectorAll('#register th')], i = h.findIndex(t => /Son kırılım|Süpürme/.test(t.textContent));
      return [h[i]?.getAttribute('aria-sort') || null, [...document.querySelectorAll('#register tbody tr')].map(t => t.cells[i]?.innerText.match(/son seans|(\d+) seans önce/)).filter(Boolean).map(m => Number(m[1] || 0))]; });
    const newest = async what => { const [sort, ages] = await first(); if (sort !== 'descending' || ages.some((x, i) => i && x < ages[i - 1])) fail(`smart money ${what}: newest not first (${sort}, ${ages.slice(0, 12)})`); };
    await newest('link');
    await p.selectOption('#view', 'genel'); await newest('overview');
    await p.selectOption('#smc', 'smcSweepDn'); await newest('sweep');
    await p.selectOption('#smc', ''); if ((await first())[0]) fail('smart money: event column stays without its sign');
    await p.selectOption('#smc', 'smcNewUp');
    if (await p.inputValue('#smc') !== 'smcNewUp' || !await p.locator('#smcNote').isVisible()) fail('smart money: the link did not choose the sign');
    const seen = async (sel, count) => { for (const [k, label] of await p.locator(sel + ' option').evaluateAll(os => os.map(o => [o.value, o.textContent]))) {
      await p.selectOption(sel, k);
      const n = (await p.locator(count).textContent()).split(' / ')[0], want = k ? label.match(/\((\d+)\)$/)?.[1] : null;
      if (want !== null && n !== want) fail(`smart money ${sel} ${k}: menu ${want}, list ${n}`);
    } };
    await seen('#smc', '#count');
    await p.click('#tabs [data-tab="nasdaq"]');
    if (await p.waitForFunction(() => document.querySelectorAll('#nqSmc option').length === 17, null, { timeout: 15000 }).catch(() => null)) await seen('#nqSmc', '#nqCount');
    else fail('smart money: Nasdaq menu not filled');
    await p.close();
  }
  // Links (urlstate.js): page, filter, view, sort and search in the query, company and tab in the hash.
  {
    const p = await b.newPage({ serviceWorkers: 'block' });
    p.on('pageerror', e => fail(`link: page error ${e.message}`));
    await p.goto(BASE + '/?sekme=liste&filtre=vq&gorunum=deger&sira=pe#NVDA/skor');
    await p.waitForSelector('#fpanel table', { timeout: 15000 }).catch(() => fail('link: NVDA/skor did not open the score card'));
    const got = await p.evaluate(() => [document.querySelector('#tabs [aria-selected=true]').dataset.tab, document.querySelector('#chips [aria-pressed=true]').textContent, document.getElementById('view').value,
      document.querySelector('#register th[aria-sort]')?.getAttribute('aria-sort'), document.querySelector('#file .subtabs [aria-selected=true]')?.dataset.k, /Yarı iletkenler/.test(document.getElementById('file').innerText)].join('|'));
    if (got !== 'list|Ucuz ve kaliteli|deger|ascending|skor|true') fail(`link: opened as ${got}`);
    await p.click('#file [role=tab][data-k="risk"]');
    if (!p.url().endsWith('#NVDA/risk')) fail(`link: a company tab is not in the address (${p.url()})`);
    await p.click('#file .close'); await p.waitForSelector('#file', { state: 'hidden' });
    await p.fill('#q', 'a'); await p.waitForTimeout(500);
    const u = new URL(p.url());
    if (u.hash || u.searchParams.get('sekme') !== 'liste' || u.searchParams.get('filtre') !== 'vq' || u.searchParams.get('ara') !== 'a') fail(`link: address after closing is ${p.url()}`);
    await p.close();
  }
  // A direct link to a Nasdaq company opens its file (its list loads after the page).
  {
    const p = await b.newPage();
    await p.goto(BASE + '/#NTRA');
    try { await p.waitForSelector('#file .snapshot', { timeout: 15000 }); } catch (e) { fail('direct link to a Nasdaq company did not open'); }
    await p.close();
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
        if (!(await page.isVisible(`#tabs button[data-tab="${t}"]`))) continue;
        await page.click(`#tabs button[data-tab="${t}"]`);
        await page.waitForTimeout(t === 'nasdaq' || t === 'macro' || t === 'factors' || t === 'lab' ? 2500 : 800);
        await check(t);
      }
      await page.goto(BASE + '/#MSFT');
      await page.waitForTimeout(2500);
      await check('#MSFT');
      await page.locator('#file button', { hasText: 'Karşılaştır' }).click();
      await page.keyboard.press('Control+k');
      await check('palette');
      await page.fill('#palQ', 'karşılaştır'); await page.keyboard.press('Enter');
      await page.waitForTimeout(800);
      await check('cmp with a company');
      await page.close();
    }
  }
  await b.close();
  console.log(failures.length ? `${failures.length} failure(s)` : 'smoke test passed');
  process.exit(failures.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
