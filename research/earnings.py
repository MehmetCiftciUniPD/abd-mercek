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
from scipy.stats import t as student
from statsmodels.stats.multitest import multipletests

from common import CLOSE, CACHE, clean, load, now_iso, save, envelope


MIN_PRIOR = 200
MIN_SIDE = 10      # events on each side of a month's comparison


def nw_t(x, lags=1):
    """Newey-West (Bartlett) t of a mean; None when fewer than 12 values or no variance."""
    x = np.asarray(x, float)
    n = len(x)
    if n < 12:
        return None
    u = x - x.mean()
    s = u @ u / n
    for l in range(1, lags + 1):
        s += 2 * (1 - l / (lags + 1)) * (u[l:] @ u[:-l]) / n
    return float(x.mean() / np.sqrt(s / n)) if s > 0 else None


def causal_quintile(df):
    """Surprise quintile of each event from the events announced BEFORE it (expanding window, at least
    MIN_PRIOR earlier events), so the group is known on the announcement day. None before that."""
    df = df.sort_values('d')
    seen, out = [], []
    for s in df['surprise']:
        if len(seen) >= MIN_PRIOR:
            rank = np.searchsorted(np.sort(seen), s, side='right') / len(seen)
            out.append(min(5, int(rank * 5) + 1))
        else:
            out.append(None)
        seen.append(s)
    return pd.Series(out, index=df.index)


def cohort_test(df, col, top, bottom, min_n=MIN_SIDE):
    """Calendar-month cohorts: the monthly difference of the mean `col` between two groups, tested with a
    Newey-West t over months (events in the same month are not independent), Student t with months - 1 degrees of freedom.
    Months with fewer than `min_n` events on a side are left out: until earnings@3 three were enough, months outside the
    reporting season with 3-7 events weighed as much as January, and a drift of 2.3 points (p 0.04) rested on them."""
    rows = []
    for m, g in df.groupby(df['d'].str[:7]):
        a, b = g.loc[top(g), col].dropna(), g.loc[bottom(g), col].dropna()
        if len(a) >= min_n and len(b) >= min_n:
            rows.append(a.mean() - b.mean())
    t = nw_t(rows)
    return {'months': len(rows), 'diff': clean(float(np.mean(rows)), 4) if rows else None, 't': clean(t, 2),
            'p': clean(2 * student.sf(abs(t), len(rows) - 1), 4) if t is not None else None}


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


def pool(out):
    """Statistics over the events of all companies."""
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
        # Inference. The quintiles above use full-sample breakpoints (descriptive only); the tests use
        # quintiles from earlier events, and calendar-month cohorts with Newey-West t.
        df['qc'] = causal_quintile(df)
        pooled['tests'] = {
            'drift20Q5Q1': cohort_test(df, 'drift20', lambda g: g['qc'] == 5, lambda g: g['qc'] == 1) if 'drift20' in df else None,
            'drift20BeatMiss': cohort_test(df, 'drift20', lambda g: g['surprise'] > 0, lambda g: g['surprise'] < 0) if 'drift20' in df else None,
            'ab1BeatMiss': cohort_test(df, 'ab1', lambda g: g['surprise'] > 0, lambda g: g['surprise'] < 0),
            'method': f'Takvim ayı kohortları (her iki yanda en az {MIN_SIDE} bilanço olan aylar), Newey-West t (1 gecikme), Student t dağılımı; dilimler yalnızca önceki olayların kırılımlarıyla. q: iki kayma sınaması birlikte (Benjamini-Hochberg).'}
        drift = [x for x in (pooled['tests']['drift20Q5Q1'], pooled['tests']['drift20BeatMiss']) if x and x['p'] is not None]
        for x, q in zip(drift, multipletests([x['p'] for x in drift], method='fdr_bh')[1] if drift else []):
            x['q'] = clean(q, 4)
    return pooled


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-age', type=float, default=7)
    ap.add_argument('--limit', type=int)
    ap.add_argument('--workers', type=int, default=2)
    ap.add_argument('--offline', action='store_true')
    args = ap.parse_args()
    members = load('universe.json')['members']
    by_y = {m['yahoo']: m['symbol'] for m in members}
    prev_doc = load('earnings.json') or {}
    prev = prev_doc.get('companies', {})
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
    out, gaps = {}, list(prev_doc.get('gaps') or []) if args.offline else []   # reprocessing fills no gap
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
    pooled = pool(out)
    save('earnings.json', {**envelope(as_of=now_iso()[:10], sources=['Yahoo Finance (yfinance) bilanço tarihleri, beklenti ve gerçekleşen EPS', 'Yahoo düzeltilmiş kapanışlar'],
                                      coverage={'companies': len(out), 'gaps': len(gaps), 'events': (pooled or {}).get('n', 0)}, methodology='earnings@3',
                                      limitations=['Sürpriz Yahoo beklentisine göredir; tepki piyasaya (SPY) göre ayarlı, olay günü saat bilgisi yaklaşık.']),
                           'generated': now_iso(), 'source': 'Yahoo Finance (yfinance get_earnings_dates) ve düzeltilmiş kapanışlar',
                           'companies': dict(sorted(out.items())), 'pooled': pooled, 'gaps': gaps})
    print(f'{len(todo)} fetched, {len(out)} companies, {len(gaps)} gaps, pooled events {pooled and pooled["n"]}')


if __name__ == '__main__':
    main()
