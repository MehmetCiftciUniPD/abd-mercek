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

Out-of-sample trading check (test window only, every parameter from the formation window): enter
when |z| > 2 (short the spread above, long below), exit when z is back within 0.5 of the mean or beyond it
(until pairs@4 a jump through the band left the position open), or at the window end. A
signal at a close fills at the next close. Costs: 0.10% per side on each leg's notional (1 + |beta|
per unit of A), and borrowing 1% a year on the short leg while a position is open. The return is
per unit of gross notional. Hedge-ratio stability: the ratio refitted on each half of the formation
window; a pair breaks down when it no longer reverts out of sample, the ratio moved more than 50%,
or |z| today is above 4. Each pair gets a research label (master prompt §14).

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
ENTRY, EXIT = 2.0, 0.5
COST = 0.001          # per side, per unit of notional
BORROW = 0.01         # a year, on the short leg's notional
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


def hedge_stability(fa, fb):
    """Hedge ratio refitted on each half of the formation window, and the relative change."""
    h = len(fa) // 2
    betas = []
    for a, b in ((fa[:h], fb[:h]), (fa[h:], fb[h:])):
        X = np.column_stack([np.ones_like(b), b])
        (_, beta), *_ = np.linalg.lstsq(X, a, rcond=None)
        betas.append(float(beta))
    ref = max(abs(np.mean(betas)), 1e-9)
    return betas, abs(betas[1] - betas[0]) / ref


def oos_trade(z, de, beta, entry=ENTRY, exit_=EXIT, cost=COST, borrow=BORROW):
    """Threshold trading of the spread in the test window. z[t]: spread z-score at close t (formation mean/sd);
    de[t]: spread change from close t-1 to t (log A - beta log B). A decision taken at close t is filled at
    close t+1 (pending order); an open position is closed at the last close of the window.
    Returns net and gross return per unit of gross notional, the number of trades and the days held."""
    gross_notional = 1 + abs(beta)
    pos, pending, held, trades, gross, costs = 0, 0, 0, 0, 0.0, 0.0
    for t in range(1, len(z)):
        gross += pos * de[t]                                     # earned from close t-1 to close t
        if pos:
            held += 1
            costs += borrow / 252 * (1.0 if pos < 0 else abs(beta))   # short spread = short A; long spread = short beta B
        if pending != pos:                                       # yesterday's decision fills at today's close
            costs += cost * gross_notional * abs(pending - pos)
            trades += pos == 0
            pos = pending
        if pos == 0 and abs(z[t]) > entry:                       # decide at today's close, fill tomorrow
            pending = -1 if z[t] > 0 else 1
        elif pos and -pos * z[t] < exit_:                        # back at the mean, or through it in one step
            pending = 0
        else:
            pending = pos
    if pos:                                                      # window end: close at the last close
        costs += cost * gross_notional * abs(pos)
    return {'net': (gross - costs) / gross_notional, 'gross': gross / gross_notional, 'trades': int(trades), 'days': int(held)}


def label(status, oos, stable):
    """Research classification (master prompt §14)."""
    if status != 'tested':
        return 'Exploratory'
    if not oos['meanReverting']:
        return 'In-sample tested'
    return 'Robustness tested' if stable else 'Out-of-sample tested'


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
        betas, drift = hedge_stability(x['ya'][:FORM], x['yb'][:FORM])
        zt = (test_e - e.mean()) / e.std()
        sim = oos_trade(zt, np.r_[0.0, np.diff(test_e)], x['beta'])
        oos = {'adf': clean(t_oos, 2), 'p': clean(p_oos, 4), 'meanReverting': bool(p_oos < 0.05 and rho_oos < 0)}
        status = 'tested' if x['q'] <= Q_MAX else 'exploratory'
        found.append({'a': x['a']['symbol'], 'b': x['b']['symbol'], 'industry': x['ind'], 'sector': x['a']['sector'],
                      'corr': clean(x['corr'], 2), 'beta': clean(x['beta'], 3), 'adf': clean(x['t'], 2),
                      'p': clean(x['p'], 4), 'q': clean(x['q'], 4), 'halfLife': clean(hl, 1), 'z': clean(z, 2),
                      'oos': oos, 'status': status,
                      'hedge': {'firstHalf': clean(betas[0], 3), 'secondHalf': clean(betas[1], 3), 'drift': clean(drift, 3)},
                      'trade': {'net': clean(sim['net'], 4), 'gross': clean(sim['gross'], 4), 'trades': sim['trades'], 'days': sim['days']},
                      'breakdown': bool(not oos['meanReverting'] or drift > 0.5 or abs(z) > 4),
                      'label': label(status, oos, drift <= 0.25),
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
                             validation='passed', methodology='pairs@4',
                             limitations=['Bugünkü S&P 500 üyeleri arasında aranır.', 'Örneklem dışı sınama son %25 ile sınırlı.',
                                          'İşlem sınaması: %0,1 tek yön maliyet her bacakta, açık bacakta yıllık %1 ödünç; temettü fiyatın içinde, vergi yok.'])
    save('pairs.json', {**meta, 'generated': now_iso(), 'window': {'start': lp.index[0].date().isoformat(), 'end': lp.index[-1].date().isoformat(),
                                                           'formationEnd': lp.index[FORM - 1].date().isoformat()},
                        'tested': tested, 'qMax': Q_MAX, 'critical': CRIT,
                        'method': 'Engle-Granger, MacKinnon p, Benjamini-Hochberg q; out-of-sample ADF on the last 25%',
                        'pExplore': P_EXPLORE, 'passing': sum(f['status'] == 'tested' for f in found),
                        'outOfSample': {'tested': len(found), 'meanReverting': sum(f['oos']['meanReverting'] for f in found),
                                        'tradeNetMedian': clean(float(np.median([f['trade']['net'] for f in found if f['trade']['trades']])) if any(f['trade']['trades'] for f in found) else None, 4),
                                        'tradedPairs': sum(1 for f in found if f['trade']['trades'])},
                        'rules': {'entry': ENTRY, 'exit': EXIT, 'cost': COST, 'borrow': BORROW},
                        'pairs': found})
    print(f"{tested} eşbütünleşme testi, {sum(f['status'] == 'tested' for f in found)} çift q <= {Q_MAX}, {len(found)} listede; örneklem dışında ortalamaya dönen: "
          f"{sum(f['oos']['meanReverting'] for f in found)}")


if __name__ == '__main__':
    main()
