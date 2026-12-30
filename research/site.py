"""Build the static public site (site/dist) from the committed data snapshots.

site/page.html is the page body; this script wraps it in a document and writes
data.json (the register and market overview), co/<SYMBOL>.json (one file per
company, fetched when its file is opened), macro.json and factors.json next
to it. Nothing here needs a key or a server.
"""
import common_profit
import data_checks
import json
import share_basis
import share_classes
import shutil

from common import DATA, ROOT, load
from industries_tr import turkish
from scorecard import older_basis

OUT = ROOT / 'site' / 'dist'
HEAD = ('<!doctype html><html lang="tr"><head><meta charset="utf-8">'
        '<link rel="manifest" href="manifest.webmanifest"><meta name="theme-color" content="#0e131b">'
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


def build(u, extras, ai, opts, ins=None, inst=None):
    """Rows for the register and one detail file per company, for one universe."""
    L = lambda name: load(name, universe=u)
    uni, prices, hist = L('universe.json'), L('prices.json'), L('price-history.json')
    if not uni or not prices:
        return None
    fund = (L('fundamentals.json') or {}).get('companies', {})
    sc = L('scorecard.json') or {'companies': {}, 'sectorMedians': {}}
    fx = L('factors.json') or {'companies': {}}
    risk = (L('risk.json') or {}).get('companies', {})
    smc = L('smc.json') or {}
    earn = (L('earnings.json') or {}).get('companies', {})
    kept = {x['ticker'] for x in prices.get('historyKept') or []}
    flagged = (L('price-anomalies.json') or {}).get('companies', {})
    rows = []
    new = sorted({m['industry'] for m in uni['members'] if m.get('industry') and not turkish(m['industry'])})
    if new:
        print('alt sektör çevirisi yok (industries_tr.py):', ', '.join(new))
    twin = share_classes.secondary(uni['members'], fund, prices['companies'])
    for m in uni['members']:
        s = m['symbol']
        if s not in prices['companies']:
            continue
        p, c, f, x = prices['companies'].get(s, {}), sc['companies'].get(s, {}), fund.get(s, {}), fx['companies'].get(s, {})
        info = f.get('info', {})
        row = {'s': s, 'n': info.get('longName') or m['name'], 'sec': m['sector']}   # sub-industry and SEC id are in co/<SYMBOL>.json: the list does not show them
        row.update({k: p.get(k) for k in ROW_PRICE})
        row.update({k: c.get(k) for k in ROW_SCORE})
        if row.get('mcap') is None and m.get('screenCap'):
            row['mcap'] = m['screenCap']  # Nasdaq list value (millions) until the scorecard has one
        if s in twin:
            row['of'] = twin[s]   # another class of the same company: the map draws the company once
        row['alpha'], row['alphaT'] = x.get('alpha'), x.get('alphaT')
        rk, op, ea = risk.get(s, {}), opts.get(s, {}), earn.get(s, {})
        row.update({'var95': rk.get('var95'), 'mdd3': rk.get('mdd3'), 'ddNow': rk.get('ddNow'), 'sortino': rk.get('sortino'),
                    'iv30': op.get('iv30'), 'ivRv': op.get('ivRv'), 'skew': op.get('skew'), 'pcVol': op.get('pcVol'), 'expMove': op.get('expMove'), 'eventMove': op.get('eventMove'), 'earnInside': op.get('earnInside'),
                    'avgMove': ea.get('avgMove'), 'beatRate': ea.get('beatRate')})
        sm = (smc.get('companies') or {}).get(s)
        row['smc'] = sm['row'] if sm else None
        row['rec'] = info.get('recommendationKey')
        row['ne'] = (f.get('nextEarnings') or [None])[0]
        if (f.get('exDividendDate') or '') >= str(p.get('date') or '9'):
            row['xd'] = f['exDividendDate']   # ex-dividend day still ahead: the calendar
        row['ai'] = s in ai
        filer = ((ins or {}).get('alias') or {}).get(s, s)   # GOOG: the company's Form 4 filings stand under one class
        isum = ((ins or {}).get('companies') or {}).get(filer) or {}
        if isum:
            row.update({'ib90': isum.get('buy90'), 'is90': isum.get('sell90'), 'icl': isum.get('cluster') or None})
        fl = ((inst or {}).get('flows') or {}).get(s)
        if fl:
            row['fb'], row['fs'] = len(fl['buy']), len(fl['sell'])
        if u != 'sp500':
            row['u'] = u
        rows.append({k: v for k, v in row.items() if v is not None})
        detail = {'s': s, 'u': u, 'm': {**m, 'industryTr': turkish(m.get('industry'))}, 'summary': f.get('summary'), 'currency': f.get('currency'), 'info': info,
                  'annual': f.get('annual'), 'quarterly': f.get('quarterly'), 'ttm': f.get('ttm'), 'held': f.get('held'), 'basis': f.get('basis'),
                  'sharesNow': share_basis.aligned(f) or None, 'epsTwice': share_basis.eps_twice(f) or None,
                  'epsAgainst': common_profit.eps_against(f) or None, 'commonFixed': f.get('commonFixed'), 'equityFixed': f.get('equityFixed'), 'sheetFixed': f.get('sheetFixed'), 'derivedQuarter': f.get('derivedQuarter'), 'yearQuarter': f.get('yearQuarter'),
                  'nextEarnings': f.get('nextEarnings'), 'epsEstimate': f.get('epsEstimate'), 'revenueEstimate': f.get('revenueEstimate'),
                  'ratings': f.get('ratings'), 'exDividendDate': f.get('exDividendDate'), 'fetched': f.get('fetched'),
                  'price': p, 'weekly': hist['companies'].get(s), 'score': {**c, 'mcap': row['mcap']} if c and c.get('mcap') is None and row.get('mcap') else c, 'factors': x,
                  'news': (extras.get('news') or {}).get(s), 'trends': (extras.get('trends') or {}).get(s),
                  'analysis': {**ai[s], 'olderBasis': True} if s in ai and older_basis(c, ai[s]['generatedAt']) else ai.get(s), 'risk': risk.get(s), 'smc': {**sm['row'], **{k: v for k, v in sm.items() if k != 'row'}, 'asOf': smc['asOf']} if sm else None, 'options': opts.get(s), 'earnings': ea.get('events'),
                  'insiders': [t for t in (ins or {}).get('tx', []) if t['s'] == filer][:40] or None, 'insiderSum': isum or None, 'insidersFrom': (ins or {}).get('from'),
                  'funds': fl, 'checks': data_checks.checks(f, c, p, prices.get('asOf'), s in kept, flagged.get(s))}
        write(OUT / 'co' / f'{s}.json', detail)
    meta = {'asOf': prices.get('asOf'), 'priceSource': prices.get('source'), 'pricesRetrieved': prices.get('retrieved'),
            'fundRetrieved': (L('fundamentals.json') or {}).get('retrieved'), 'scoreGenerated': sc.get('generated'),
            'factorWindow': fx.get('window'), 'universeRetrieved': uni.get('retrieved'), 'smcAsOf': smc.get('asOf'), 'count': len(rows)}
    return {'rows': rows, 'meta': meta, 'sc': sc, 'prices': prices, 'hist': hist, 'fx': fx, 'uni': uni}


def main():
    extras = load('extras.json') or {}
    ai = load('ai-analyses.json') or {}
    o = load('options.json') or {}
    ins, inst = load('insiders.json'), load('institutions.json')
    opts = o.get('companies', {})
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    sp = build('sp500', extras, ai, opts, ins, inst)
    meta = {**sp['meta'], 'aiCount': len(ai), 'providers': extras.get('providers') or {}, 'optionsGenerated': o.get('generated')}
    prices, hist, sc, fx = sp['prices'], sp['hist'], sp['sc'], sp['fx']
    nq = build('nasdaq', extras, ai, {}, ins, inst)
    if nq:
        meta['nasdaqCount'] = len(nq['rows'])
        write(OUT / 'data-nasdaq.json', {'meta': {**nq['meta'], 'note': nq['uni'].get('note'), 'minCap': nq['uni'].get('minCap')},
                                         'rows': nq['rows'], 'sectorMedians': nq['sc'].get('sectorMedians')})
        r = load('returns.json', universe='nasdaq')
        if r:
            write(OUT / 'lab' / 'returns-nasdaq.json', r)
    # The Lab files this build writes (below), so the page does not request one that is absent (insiders.json and
    # institutions.json need SEC_USER_AGENT; a 404 is a console error on every Lab visit).
    meta['insidersFrom'] = (ins or {}).get('from')
    # Every stored purchase had its footnotes read, so the page may say that offering purchases are marked.
    meta['insidersNotes'] = bool(ins) and all('off' in t for t in ins.get('tx', []) if t['code'] == 'P')
    meta['lab'] = sorted([n for n in ('returns.json', 'backtest.json', 'regime.json', 'pairs.json') if load(n)]
                         + (['returns-nasdaq.json'] if nq and load('returns.json', universe='nasdaq') else [])
                         + (['insiders.json'] if ins else []) + (['institutions.json'] if inst else [])
                         + (['earnings.json'] if load('earnings.json') else []))
    write(OUT / 'data.json', {'meta': meta, 'rows': sp['rows'], 'benchmarks': prices.get('benchmarks'), 'sectorEtf': prices.get('sectorEtf'),
                              'sectorMedians': sc.get('sectorMedians'), 'benchHistory': hist.get('benchmarks'),
                              'sentiment': extras.get('sentiment') or [], 'health': load('health.json')})
    if load('macro.json'):
        write(OUT / 'macro.json', load('macro.json'))
    if load('sector-macro.json'):
        write(OUT / 'sector-macro.json', load('sector-macro.json'))
    if fx.get('factors'):
        write(OUT / 'factors.json', {k: fx[k] for k in ('source', 'retrieved', 'window', 'names', 'factors', 'dates')})
    for name in ('returns.json', 'backtest.json', 'regime.json'):
        if load(name):
            write(OUT / 'lab' / name, load(name))
    if load('pairs.json'):
        pairs = load('pairs.json')
        write(OUT / 'lab' / 'pairs.json', {**pairs, 'pairs': [{**p, 'industryTr': turkish(p.get('industry'))} for p in pairs['pairs']]})
    if ins:
        write(OUT / 'lab' / 'insiders.json', {k: ins[k] for k in ('generated', 'source', 'keepDays', 'tx', 'companies')} | {'from': ins.get('from')})
    if inst:
        write(OUT / 'lab' / 'institutions.json', inst)
    e = load('earnings.json')
    if e:
        write(OUT / 'lab' / 'earnings.json', {'generated': e['generated'], 'pooled': e.get('pooled')})
    body = (ROOT / 'site' / 'page.html').read_text()
    (OUT / 'index.html').write_text(HEAD + body + '</body></html>')
    for f in (ROOT / 'site' / 'static').iterdir():
        shutil.copy(f, OUT / f.name)
    (OUT / '.nojekyll').write_text('')
    size = sum(p.stat().st_size for p in OUT.rglob('*') if p.is_file())
    print(f"{len(sp['rows'])} S&P 500 + {len(nq['rows']) if nq else 0} Nasdaq companies, site {size / 1e6:.1f} MB")


if __name__ == '__main__':
    main()
