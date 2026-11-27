"""Build the static public site (site/dist) from the committed data snapshots.

site/page.html is the page body; this script wraps it in a document and writes
data.json (the register and market overview), co/<SYMBOL>.json (one file per
company, fetched when its file is opened), macro.json and factors.json next
to it. Nothing here needs a key or a server.
"""
import json
import shutil

from common import DATA, ROOT, load

OUT = ROOT / 'site' / 'dist'
HEAD = ('<!doctype html><html lang="tr"><head><meta charset="utf-8">'
        '<link rel="manifest" href="manifest.webmanifest"><meta name="theme-color" content="#0b5c6e">'
        '<link rel="icon" href="icon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="icon-192.png">'
        '<meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="ABD Mercek">'
        '<meta name="description" content="S&amp;P 500 şirketleri: fiyat, mali tablolar, skor kartı, Fama-French faktörleri ve FRED makro göstergeleri.">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<style>body{margin:0}[hidden]{display:none!important}img{max-width:100%}</style></head><body>')
ROW_PRICE = ['close', 'd1', 'w1', 'm1', 'ytd', 'y1', 'relSpy', 'relSector', 'vol', 'beta', 'rsi', 'ma200', 'hi52', 'lo52']
ROW_SCORE = ['mcap', 'pe', 'evEbitda', 'pb', 'fcfYield', 'divYield', 'shareholderYield', 'roic', 'roe', 'opMargin', 'revCagr3',
             'netDebtEbitda', 'fScore', 'altmanZ', 'greenblatt', 'value', 'quality', 'momentum', 'lowVol', 'composite', 'targetUpside']


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(',', ':')))


def main():
    uni = load('universe.json')
    prices = load('prices.json')
    hist = load('price-history.json')
    fund = (load('fundamentals.json') or {}).get('companies', {})
    sc = load('scorecard.json') or {'companies': {}, 'sectorMedians': {}}
    fx = load('factors.json') or {'companies': {}}
    extras = load('extras.json') or {}
    ai = load('ai-analyses.json') or {}
    risk = (load('risk.json') or {}).get('companies', {})
    opts = (load('options.json') or {}).get('companies', {})
    earn = (load('earnings.json') or {}).get('companies', {})
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    rows = []
    for m in uni['members']:
        s = m['symbol']
        p, c, f, x = prices['companies'].get(s, {}), sc['companies'].get(s, {}), fund.get(s, {}), fx['companies'].get(s, {})
        info = f.get('info', {})
        row = {'s': s, 'n': info.get('longName') or m['name'], 'sec': m['sector'], 'ind': m['industry']}
        row.update({k: p.get(k) for k in ROW_PRICE})
        row.update({k: c.get(k) for k in ROW_SCORE})
        row['alpha'] = x.get('alpha')
        rk, op, ea = risk.get(s, {}), opts.get(s, {}), earn.get(s, {})
        row.update({'var95': rk.get('var95'), 'mdd3': rk.get('mdd3'), 'ddNow': rk.get('ddNow'), 'sortino': rk.get('sortino'),
                    'iv30': op.get('iv30'), 'ivRv': op.get('ivRv'), 'skew': op.get('skew'), 'pcVol': op.get('pcVol'), 'expMove': op.get('expMove'), 'eventMove': op.get('eventMove'),
                    'avgMove': ea.get('avgMove'), 'beatRate': ea.get('beatRate')})
        row['rec'] = info.get('recommendationKey')
        row['ne'] = (f.get('nextEarnings') or [None])[0]
        row['ai'] = s in ai
        rows.append({k: v for k, v in row.items() if v is not None})
        detail = {'s': s, 'm': m, 'summary': f.get('summary'), 'currency': f.get('currency'), 'info': info,
                  'annual': f.get('annual'), 'quarterly': f.get('quarterly'), 'ttm': f.get('ttm'),
                  'nextEarnings': f.get('nextEarnings'), 'epsEstimate': f.get('epsEstimate'), 'revenueEstimate': f.get('revenueEstimate'),
                  'ratings': f.get('ratings'), 'exDividendDate': f.get('exDividendDate'), 'fetched': f.get('fetched'),
                  'price': p, 'weekly': hist['companies'].get(s), 'score': c, 'factors': x,
                  'news': (extras.get('news') or {}).get(s), 'trends': (extras.get('trends') or {}).get(s),
                  'analysis': ai.get(s), 'risk': risk.get(s), 'options': opts.get(s), 'earnings': ea.get('events')}
        write(OUT / 'co' / f'{s}.json', detail)
    meta = {'asOf': prices.get('asOf'), 'priceSource': prices.get('source'), 'pricesRetrieved': prices.get('retrieved'),
            'fundRetrieved': (load('fundamentals.json') or {}).get('retrieved'), 'scoreGenerated': sc.get('generated'),
            'factorWindow': fx.get('window'), 'universeRetrieved': uni.get('retrieved'), 'count': len(rows), 'aiCount': len(ai),
            'providers': extras.get('providers') or {}}
    write(OUT / 'data.json', {'meta': meta, 'rows': rows, 'benchmarks': prices.get('benchmarks'), 'sectorEtf': prices.get('sectorEtf'),
                              'sectorMedians': sc.get('sectorMedians'), 'benchHistory': hist.get('benchmarks'),
                              'sentiment': extras.get('sentiment') or [], 'health': load('health.json')})
    if load('macro.json'):
        write(OUT / 'macro.json', load('macro.json'))
    if fx.get('factors'):
        write(OUT / 'factors.json', {k: fx[k] for k in ('source', 'retrieved', 'window', 'names', 'factors', 'dates')})
    for name in ('returns.json', 'backtest.json', 'regime.json', 'pairs.json'):
        if load(name):
            write(OUT / 'lab' / name, load(name))
    e = load('earnings.json')
    if e:
        write(OUT / 'lab' / 'earnings.json', {'generated': e['generated'], 'pooled': e.get('pooled')})
    o = load('options.json')
    if o:
        meta['optionsGenerated'] = o.get('generated')
        write(OUT / 'data.json', {**json.loads((OUT / 'data.json').read_text()), 'meta': meta})
    body = (ROOT / 'site' / 'page.html').read_text()
    (OUT / 'index.html').write_text(HEAD + body + '</body></html>')
    for f in (ROOT / 'site' / 'static').iterdir():
        shutil.copy(f, OUT / f.name)
    (OUT / '.nojekyll').write_text('')
    size = sum(p.stat().st_size for p in OUT.rglob('*') if p.is_file())
    print(f'{len(rows)} companies, site {size / 1e6:.1f} MB')


if __name__ == '__main__':
    main()
