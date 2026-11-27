"""Statistical-arbitrage pair screen inside GICS sub-industries.

For every pair of members in the same sub-industry, over the last two years
of daily log prices:
- hedge ratio from ordinary least squares (A on B),
- Engle-Granger test: augmented Dickey-Fuller regression (one lag) on the
  spread; the pair passes when the t-statistic is below -3.37, the 5%
  critical value for two variables (MacKinnon),
- half-life of mean reversion from the AR(1) coefficient,
- current z-score of the spread against its two-year mean and deviation.

Writes data/pairs.json with the passing pairs (correlation of returns at least
0.5, half-life 2-120 days) and a weekly z-score history for the 80 pairs
with the largest current |z|. A cointegrated pair can stop being one; this is
a screen, not a trading signal.
"""
import itertools

import numpy as np
import pandas as pd

from common import CACHE, clean, load, now_iso, save

CRIT = -3.37
DAYS = 504


def adf_t(e):
    de = np.diff(e)
    y, x1, x2 = de[1:], e[1:-1], de[:-1]
    X = np.column_stack([np.ones_like(x1), x1, x2])
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ b
    s2 = resid @ resid / (len(y) - 3)
    se = np.sqrt(s2 * np.linalg.inv(X.T @ X)[1, 1])
    return b[1] / se, b[1]


def main():
    close = pd.read_pickle(CACHE / 'close.pkl')
    members = load('universe.json')['members']
    groups = {}
    for m in members:
        if m['yahoo'] in close:
            groups.setdefault(m['industry'], []).append(m)
    lp = np.log(close.iloc[-DAYS:])
    rets = lp.diff()
    found, tested = [], 0
    for ind, ms in groups.items():
        for a, b in itertools.combinations(ms, 2):
            pa, pb = lp[a['yahoo']], lp[b['yahoo']]
            ok = pa.notna() & pb.notna()
            if ok.sum() < DAYS * 0.9:
                continue
            tested += 1
            ya, yb = pa[ok].values, pb[ok].values
            corr = np.corrcoef(np.diff(ya), np.diff(yb))[0, 1]
            if corr < 0.5:
                continue
            X = np.column_stack([np.ones_like(yb), yb])
            (c, beta), *_ = np.linalg.lstsq(X, ya, rcond=None)
            e = ya - c - beta * yb
            t, rho = adf_t(e)
            if t > CRIT or rho >= 0:
                continue
            hl = -np.log(2) / np.log(1 + rho)
            if not 2 <= hl <= 120:
                continue
            z = (e[-1] - e.mean()) / e.std()
            found.append({'a': a['symbol'], 'b': b['symbol'], 'industry': ind, 'sector': a['sector'], 'corr': clean(corr, 2),
                          'beta': clean(beta, 3), 'adf': clean(t, 2), 'halfLife': clean(hl, 1), 'z': clean(z, 2),
                          '_e': pd.Series(e, index=pa[ok].index)})
    found.sort(key=lambda x: -abs(x['z']))
    for i, f in enumerate(found):
        e = f.pop('_e')
        if i < 80:
            zs = ((e - e.mean()) / e.std()).resample('W-FRI').last()
            zs = zs[zs.index > zs.index[-1] - pd.Timedelta(days=365)]
            f['zh'] = {'d': [d.date().isoformat() for d in zs.index], 'v': [round(float(v), 2) for v in zs.values]}
    save('pairs.json', {'generated': now_iso(), 'window': {'start': lp.index[0].date().isoformat(), 'end': lp.index[-1].date().isoformat()},
                        'tested': tested, 'critical': CRIT, 'pairs': found})
    print(f'{tested} pairs tested, {len(found)} pass; top |z|:', [(f['a'], f['b'], f['z']) for f in found[:5]])


if __name__ == '__main__':
    main()
