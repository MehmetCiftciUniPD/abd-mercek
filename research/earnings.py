"""Earnings surprises and the price reaction around them (yfinance get_earnings_dates).

For every member, the last eight reported quarters: EPS estimate, reported EPS,
surprise, the reaction-day return and the drift after it. An announcement
before 16:00 New York time (before the open or during the session) is priced
on the same day; after-close ones on the next trading day. Returns are also given net of SPY
(abnormal). Drift runs from the reaction-day close to 5 and 20 trading days
later, so it starts after the announcement is known.

Raw responses are cached under .cache/earn/; --max-age and --limit work as in
fundamentals.py (oldest records first, the committed file counts as fresh).
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import yfinance as yf

from common import CLOSE, CACHE, clean, load, now_iso, save, envelope


def age_days(iso):
    return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds() / 86400 if iso else float('inf')


def fetch(yahoo):
    df = yf.Ticker(yahoo).get_earnings_dates(limit=16)
    if df is None or df.empty:
        raise RuntimeError('bilanço tarihi dönmedi')
    rows = []
    for ts, r in df.iterrows():
        rows.append({'ts': pd.Timestamp(ts).tz_convert('America/New_York').isoformat(), 'est': clean(r.get('EPS Estimate')),
                     'eps': clean(r.get('Reported EPS')), 'surprise': clean(r.get('Surprise(%)'))})
    return {'fetched': datetime.now(timezone.utc).replace(microsecond=0).isoformat(), 'rows': rows}


def reactions(raw, px, spy):
    out = []
    idx = px.dropna().index
    for r in raw['rows']:
        if r['eps'] is None:
            continue
        ts = pd.Timestamp(r['ts'])
        d = pd.Timestamp(ts.date())
        pos = idx.searchsorted(d)
        if ts.hour >= 16:  # after the close: next session reacts
            pos = pos + 1 if pos < len(idx) and idx[pos] == d else pos
        if pos <= 0 or pos >= len(idx):
            continue
        day, before = idx[pos], idx[pos - 1]
        rec = {'d': ts.date().isoformat(), 'time': 'kapanış sonrası' if ts.hour >= 16 else 'açılış öncesi' if ts.hour < 10 else 'seans içi', 'est': r['est'], 'eps': r['eps'],
               'surprise': clean(r['surprise'] / 100 if r['surprise'] is not None else None, 4)}
        r1 = px[day] / px[before] - 1
        s1 = spy[day] / spy[before] - 1
        rec['r1'], rec['ab1'] = clean(r1, 4), clean(r1 - s1, 4)
        for n in (5, 20):
            if pos + n < len(idx):
                end = idx[pos + n]
                rn, sn = px[end] / px[day] - 1, spy[end] / spy[day] - 1
                rec[f'drift{n}'] = clean(rn - sn, 4)
        out.append(rec)
    return out[:8]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-age', type=float, default=7)
    ap.add_argument('--limit', type=int)
    ap.add_argument('--workers', type=int, default=2)
    ap.add_argument('--offline', action='store_true')
    args = ap.parse_args()
    members = load('universe.json')['members']
    by_y = {m['yahoo']: m['symbol'] for m in members}
    prev = (load('earnings.json') or {}).get('companies', {})
    close = pd.read_pickle(CLOSE)
    spy = close['SPY']

    def cache(y):
        p = CACHE / 'earn' / f'{y}.json'
        return json.loads(p.read_text()) if p.exists() else None
    ages = {y: min(age_days((prev.get(s) or {}).get('fetched')), age_days((cache(y) or {}).get('fetched'))) for y, s in by_y.items()}
    todo = [] if args.offline else sorted((y for y in by_y if ages[y] > args.max_age), key=lambda y: -ages[y])
    if args.limit is not None:
        todo = todo[:args.limit]

    def job(y):
        for attempt in range(3):
            try:
                raw = fetch(y)
                (CACHE / 'earn').mkdir(parents=True, exist_ok=True)
                (CACHE / 'earn' / f'{y}.json').write_text(json.dumps(raw))
                return y, raw, None
            except Exception as e:
                err = str(e)[:140]
                time.sleep(4 * (attempt + 1))
        return y, None, err
    out, gaps = {}, []
    with ThreadPoolExecutor(args.workers) as ex:
        for f in as_completed([ex.submit(job, y) for y in todo]):
            y, raw, err = f.result()
            if raw is None:
                gaps.append({'symbol': by_y[y], 'reason': err})
            elif y in close:
                out[by_y[y]] = {'fetched': raw['fetched'], 'events': reactions(raw, close[y], spy)}
    for y, s in by_y.items():
        if s in out:
            continue
        c = cache(y)
        if c and y in close and age_days(c['fetched']) <= age_days((prev.get(s) or {}).get('fetched')):
            out[s] = {'fetched': c['fetched'], 'events': reactions(c, close[y], spy)}
        elif s in prev:
            out[s] = prev[s]
    for s, rec in out.items():
        ev = rec['events']
        moves = [abs(e['r1']) for e in ev if e.get('r1') is not None]
        beats = [e for e in ev if e.get('surprise') is not None]
        rec['avgMove'] = clean(np.mean(moves), 4) if len(moves) >= 4 else None
        rec['beatRate'] = clean(np.mean([e['surprise'] > 0 for e in beats]), 2) if len(beats) >= 4 else None
    # Pooled statistics across all events.
    ev = [e for r in out.values() for e in r['events'] if e.get('surprise') is not None and e.get('ab1') is not None]
    pooled = None
    if len(ev) >= 200:
        df = pd.DataFrame(ev)
        df['q'] = pd.qcut(df['surprise'].rank(method='first'), 5, labels=[1, 2, 3, 4, 5])
        g = df.groupby('q', observed=True)
        pooled = {'n': len(df), 'buckets': [{'q': int(q), 'surpriseMed': clean(x['surprise'].median(), 4), 'ab1': clean(x['ab1'].mean(), 4),
                                             'drift5': clean(x['drift5'].mean(), 4) if 'drift5' in x else None,
                                             'drift20': clean(x['drift20'].mean(), 4) if 'drift20' in x else None, 'n': len(x)} for q, x in g],
                  'beat': clean((df['surprise'] > 0).mean(), 3),
                  'ab1Beat': clean(df.loc[df['surprise'] > 0, 'ab1'].mean(), 4), 'ab1Miss': clean(df.loc[df['surprise'] < 0, 'ab1'].mean(), 4)}
    save('earnings.json', {**envelope(as_of=now_iso()[:10], sources=['Yahoo Finance (yfinance) bilanço tarihleri, beklenti ve gerçekleşen EPS', 'Yahoo düzeltilmiş kapanışlar'],
                                      coverage={'companies': len(out), 'gaps': len(gaps), 'events': (pooled or {}).get('n', 0)}, methodology='earnings@1',
                                      limitations=['Sürpriz Yahoo beklentisine göredir; tepki piyasaya (SPY) göre ayarlı, olay günü saat bilgisi yaklaşık.']),
                           'generated': now_iso(), 'source': 'Yahoo Finance (yfinance get_earnings_dates) ve düzeltilmiş kapanışlar',
                           'companies': dict(sorted(out.items())), 'pooled': pooled, 'gaps': gaps})
    print(f'{len(todo)} fetched, {len(out)} companies, {len(gaps)} gaps, pooled events {pooled and pooled["n"]}')


if __name__ == '__main__':
    main()
