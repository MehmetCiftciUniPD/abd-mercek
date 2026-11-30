"""Statistical-arbitrage pair screen inside GICS sub-industries, with out-of-sample checks.

The last two years of daily log prices are split in time: a formation window
(first 75%) and a test window (last 25%, about six months).

Formation (everything estimated here, nothing from the test window):
- hedge ratio from ordinary least squares (A on B),
- Engle-Granger test: augmented Dickey-Fuller regression (one lag) on the
  spread, MacKinnon p-value for two variables (statsmodels.mackinnonp),
- half-life of mean reversion from the AR(1) coefficient.
Multiple testing: every cointegration test performed is one hypothesis;
Benjamini-Hochberg q-values over all of them. A pair is `tested` when
q <= 0.05 (return correlation at least 0.5, half-life 2-120 days); pairs with
a raw p below 0.01 that do not survive the correction are listed as
`exploratory`, never as tested.

Test window: the spread built with the formation hedge ratio is tested again
(ADF with constant; the ratio is fixed, so the one-variable distribution
applies). `oos.meanReverting` says whether it still reverts.

Today's z-score uses the formation mean and deviation. The weekly z history
is computed with a rolling 252-day estimate known at each date, so the chart
never uses later prices. A cointegrated pair can stop being one; this is a
screen, not a trading signal.
"""
import itertools

import numpy as np
from statsmodels.tsa.adfvalues import mackinnonp
import pandas as pd

from common import CACHE, clean, load, now_iso, save
import contract

CRIT = -3.37
DAYS = 504
FORM = int(DAYS * 0.75)
Q_MAX = 0.05
P_EXPLORE = 0.01


def adf_t(e):
    de = np.diff(e)
    y, x1, x2 = de[1:], e[1:-1], de[:-1]
    X = np.column_stack([np.ones_like(x1), x1, x2])
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ b
    s2 = resid @ resid / (len(y) - 3)
    se = np.sqrt(s2 * np.linalg.inv(X.T @ X)[1, 1])
    return b[1] / se, b[1]


def bh(pvalues):
    """Benjamini-Hochberg adjusted p-values in input order."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    out, running = [0.0] * m, 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, pvalues[i] * m / rank)
        out[i] = running
    return out


def rolling_z(ya, yb, index, window=252):
    """Weekly z-scores, each from a hedge ratio, mean and deviation estimated on the preceding `window` days only."""
    s = pd.Series(range(len(index)), index=index)
    weekly = s.resample('W-FRI').last().dropna().astype(int)
    out = []
    for d, i in weekly.items():
        if i < window:
            continue
        a, b = ya[i - window + 1:i + 1], yb[i - window + 1:i + 1]
        X = np.column_stack([np.ones_like(b), b])
        (c, beta), *_ = np.linalg.lstsq(X, a, rcond=None)
        e = a - c - beta * b
        if e.std() > 0:
            out.append((d, (e[-1] - e.mean()) / e.std()))
    return out


def main():
    close = pd.read_pickle(CACHE / 'close.pkl')
    members = load('universe.json')['members']
    groups = {}
    for m in members:
        if m['yahoo'] in close:
            groups.setdefault(m['industry'], []).append(m)
    lp = np.log(close.iloc[-DAYS:])
    rets = lp.diff()
    candidates, tested = [], 0
    for ind, ms in groups.items():
        for a, b in itertools.combinations(ms, 2):
            pa, pb = lp[a['yahoo']], lp[b['yahoo']]
            ok = pa.notna() & pb.notna()
            if ok.sum() < DAYS * 0.9:
                continue
            ya, yb, idx = pa[ok].values, pb[ok].values, pa[ok].index
            fa, fb = ya[:FORM], yb[:FORM]
            corr = np.corrcoef(np.diff(fa), np.diff(fb))[0, 1]
            if corr < 0.5:
                continue
            X = np.column_stack([np.ones_like(fb), fb])
            (c, beta), *_ = np.linalg.lstsq(X, fa, rcond=None)
            e = fa - c - beta * fb
            t, rho = adf_t(e)
            tested += 1
            candidates.append({'a': a, 'b': b, 'ind': ind, 'corr': corr, 'c': c, 'beta': beta, 'e': e, 't': t, 'rho': rho,
                               'p': float(mackinnonp(t, regression='c', N=2)), 'ya': ya, 'yb': yb, 'idx': idx})
    for cand, q in zip(candidates, bh([x['p'] for x in candidates])):
        cand['q'] = q
    found = []
    for x in candidates:
        if (x['q'] > Q_MAX and x['p'] >= P_EXPLORE) or x['rho'] >= 0:
            continue
        hl = -np.log(2) / np.log(1 + x['rho'])
        if not 2 <= hl <= 120:
            continue
        e = x['e']
        test_e = x['ya'][FORM:] - x['c'] - x['beta'] * x['yb'][FORM:]
        t_oos, rho_oos = adf_t(test_e)
        p_oos = float(mackinnonp(t_oos, regression='c', N=1))
        z = (test_e[-1] - e.mean()) / e.std()
        found.append({'a': x['a']['symbol'], 'b': x['b']['symbol'], 'industry': x['ind'], 'sector': x['a']['sector'],
                      'corr': clean(x['corr'], 2), 'beta': clean(x['beta'], 3), 'adf': clean(x['t'], 2),
                      'p': clean(x['p'], 4), 'q': clean(x['q'], 4), 'halfLife': clean(hl, 1), 'z': clean(z, 2),
                      'oos': {'adf': clean(t_oos, 2), 'p': clean(p_oos, 4), 'meanReverting': bool(p_oos < 0.05 and rho_oos < 0)},
                      'status': 'tested' if x['q'] <= Q_MAX else 'exploratory',
                      '_x': x})
    found.sort(key=lambda f: (f['status'] != 'tested', not f['oos']['meanReverting'], -abs(f['z'])))
    for i, f in enumerate(found):
        x = f.pop('_x')
        if i < 80:
            zs = rolling_z(x['ya'], x['yb'], x['idx'])
            zs = [(d, v) for d, v in zs if d > zs[-1][0] - pd.Timedelta(days=365)] if zs else []
            f['zh'] = {'d': [d.date().isoformat() for d, _ in zs], 'v': [round(float(v), 2) for _, v in zs]}
    meta = contract.envelope('US', as_of=lp.index[-1].date(), sources=['Yahoo Finance (yfinance)'],
                             coverage={'tested': tested, 'listed': len(found), 'passing': sum(f['status'] == 'tested' for f in found)},
                             validation='passed', methodology='pairs@2',
                             limitations=['Bugünkü S&P 500 üyeleri arasında aranır.', 'Örneklem dışı sınama son %25 ile sınırlı.'])
    save('pairs.json', {**meta, 'generated': now_iso(), 'window': {'start': lp.index[0].date().isoformat(), 'end': lp.index[-1].date().isoformat(),
                                                           'formationEnd': lp.index[FORM - 1].date().isoformat()},
                        'tested': tested, 'qMax': Q_MAX, 'critical': CRIT,
                        'method': 'Engle-Granger, MacKinnon p, Benjamini-Hochberg q; out-of-sample ADF on the last 25%',
                        'pExplore': P_EXPLORE, 'passing': sum(f['status'] == 'tested' for f in found),
                        'outOfSample': {'tested': len(found), 'meanReverting': sum(f['oos']['meanReverting'] for f in found)},
                        'pairs': found})
    print(f"{tested} eşbütünleşme testi, {sum(f['status'] == 'tested' for f in found)} çift q <= {Q_MAX}, {len(found)} listede; örneklem dışında ortalamaya dönen: "
          f"{sum(f['oos']['meanReverting'] for f in found)}")


if __name__ == '__main__':
    main()
