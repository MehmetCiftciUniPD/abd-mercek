"""Risk measures, weekly return matrix and the market regime panel.

Reads the daily closes cached by prices.py (.cache/close.pkl) and macro.json.
Writes:
- data/risk.json: per member one-day historical VaR and CVaR (95%, last 252
  days), three-year maximum and current drawdown, Sortino ratio (target 0, no
  risk-free rate; `sortino`), correlation
  with SPY and a 63-day rolling beta sampled weekly over three years.
- data/returns.json: three years of weekly simple returns for every member and
  SPY, for the portfolio lab (computed in the browser).
- data/regime.json: recession probability from the yield curve (New York Fed
  probit on the 10-year minus 3-month spread), market breadth (share of
  members above their 200-day average), SPY trend, VIX and high-yield spread
  percentiles, the Sahm indicator and a rule-based regime label.
"""
import math

import numpy as np
import pandas as pd

from common import CLOSE, UNIVERSE, CACHE, clean, load, now_iso, save, envelope, weekly

# Estrella-Mishkin / New York Fed: P(the economy is in recession twelve months ahead; neither "within" nor "starts") = N(a + b * spread)
PROBIT_A, PROBIT_B = -0.5333, -0.6330


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def sortino(r):
    """Yearly mean return over the downside deviation: the root mean square of min(r, 0) over ALL days. Until risk@2 it was
    taken over the falling days alone, which made every ratio about 30% smaller in size."""
    r = r.dropna()
    down = np.sqrt((np.minimum(r, 0) ** 2).mean() * 252)
    return clean(r.mean() * 252 / down, 2) if (r < 0).sum() > 20 and down > 0 else None


def tr(x, d=1):
    return f'{x:.{d}f}'.replace('.', ',').replace('-', '−')


def years(series):
    s = pd.Series(series).dropna()
    return round((s.index[-1] - s.index[0]).days / 365.25) if len(s) > 1 else 0


def pct_rank(series, value):
    s = pd.Series(series).dropna()
    return clean((s < value).mean() * 100, 0) if len(s) else None


def main():
    close = pd.read_pickle(CLOSE)
    members = load('universe.json')['members']
    spy = close['SPY'].dropna()
    daily = close.pct_change(fill_method=None)
    last = close.index[-1]
    y1 = daily[daily.index > last - pd.Timedelta(days=365)]
    y3 = close[close.index > last - pd.Timedelta(days=365 * 3)]
    spy_r = daily['SPY']
    out = {}
    for m in members:
        y = m['yahoo']
        if y not in close or close[y].dropna().size < 260:
            continue
        r = y1[y].dropna()
        q = r.quantile(0.05)
        px3 = y3[y].dropna()
        dd = px3 / px3.cummax() - 1
        rec = {'var95': clean(-q, 4), 'cvar95': clean(-r[r <= q].mean(), 4), 'mdd3': clean(dd.min(), 4), 'ddNow': clean(dd.iloc[-1], 4),
               'sortino': sortino(r),
               'corrSpy': clean(r.corr(spy_r.reindex(r.index)), 2)}
        both = pd.concat([daily[y], spy_r], axis=1, join='inner').dropna()
        both.columns = ['a', 'b']
        both = both[both.index > last - pd.Timedelta(days=365 * 3 + 90)]
        beta = (both['a'].rolling(63).cov(both['b']) / both['b'].rolling(63).var()).dropna()
        beta = weekly(beta[beta.index > last - pd.Timedelta(days=365 * 3)])[0].dropna()
        rec['betaRoll'] = {'d': [d.date().isoformat() for d in beta.index], 'v': [round(float(v), 2) for v in beta.values]}
        out[m['symbol']] = rec
    save('risk.json', {**envelope(as_of=last.date(), sources=['Yahoo düzeltilmiş günlük kapanışlar'], coverage={'companies': len(out)}, methodology='risk@2',
                                  limitations=['Tarihsel simülasyon: geçmiş bir yıl tekrarlanır varsayımı; kuyruk olayları eksik temsil edilebilir.']),
                       'generated': now_iso(), 'asOf': last.date().isoformat(), 'method': 'Tarihsel simülasyon, son bir yılın (≈252 işlem günü) günlük getirileri; düşüş 3 yıl', 'companies': out})

    # Weekly returns for the portfolio lab.
    # Complete weeks only: an unfinished week's return is a shorter-horizon return, so it is left out.
    wk, unfinished = weekly(close[close.index > last - pd.Timedelta(days=365 * 3 + 7)])
    if unfinished:
        wk = wk.iloc[:-1]
    wr = wk.pct_change(fill_method=None).iloc[1:]
    rets = {}
    for m in members:
        y = m['yahoo']
        if y in wr and wr[y].notna().sum() >= 100:
            rets[m['symbol']] = [None if pd.isna(v) else round(float(v), 4) for v in wr[y].values]
    rets['SPY'] = [None if pd.isna(v) else round(float(v), 4) for v in wr['SPY'].values]   # missing stays null
    save('returns.json', {**envelope(as_of=wr.index[-1].date(), sources=['Yahoo düzeltilmiş kapanışlar (haftalık, cuma)'], coverage={'series': len(rets), 'weeks': len(wr)},
                                     methodology='returns@3', limitations=['Yalnızca tamamlanmış haftalar; süren hafta dışarıda.', 'Eksik hafta boş (null) kalır, SPY dahil.']),
                          'generated': now_iso(), 'freq': 'haftalık (cuma)', 'dates': [d.date().isoformat() for d in wr.index], 'r': rets})

    if UNIVERSE != 'sp500':
        print(f'{len(out)} risk records, {len(rets)} return series ({UNIVERSE}; regime is S&P 500 only)')
        return
    # Regime.
    macro = load('macro.json')['series']
    def hist(sid):
        x = macro.get(sid)
        return pd.Series(x['h']['v'], index=pd.to_datetime(x['h']['d'])).dropna() if x else pd.Series(dtype=float)
    spread = hist('T10Y3M').resample('ME').mean().dropna()
    prob = spread.apply(lambda s: ncdf(PROBIT_A + PROBIT_B * s) * 100)
    ma200 = spy.rolling(200).mean()
    syms = [m['yahoo'] for m in members if m['yahoo'] in close]
    px = close[syms]
    ma = px.rolling(200).mean()
    valid = ma.notna() & px.notna()
    n = valid.sum(axis=1).replace(0, np.nan)
    breadth = (((px > ma) & valid).sum(axis=1) / n * 100).dropna()
    breadth = weekly(breadth[breadth.index > last - pd.Timedelta(days=365 * 3)])[0]
    vix, hy = hist('VIXCLS'), hist('BAMLH0A0HYM2')
    trend = spy.iloc[-1] / ma200.iloc[-1] - 1
    sahm = macro.get('SAHMREALTIME', {}).get('value')
    now = {'recessionProb': clean(prob.iloc[-1], 1), 'spread': clean(spread.iloc[-1], 2), 'breadth': clean(breadth.iloc[-1], 1),
           'spyVs200': clean(trend, 4), 'vix': clean(vix.iloc[-1], 2), 'vixPct': pct_rank(vix, vix.iloc[-1]),
           'hy': clean(hy.iloc[-1], 2), 'hyPct': pct_rank(hy, hy.iloc[-1]), 'sahm': sahm}
    rules = [
        ('SPY 200 günlük ortalamanın', trend > 0, trend < 0, f"{'üstünde' if trend > 0 else 'altında'} ({'+' if trend > 0 else '−'}%{tr(abs(trend) * 100)})"),
        ('200 günlük ortalamasının üstündeki hisse oranı', now['breadth'] > 60, now['breadth'] < 40, f"%{tr(now['breadth'], 0)} (>60 olumlu, <40 olumsuz)"),
        ('VIX', now['vix'] < 20, now['vix'] > 28, f"{tr(now['vix'])}, son {years(vix)} yılın {tr(now['vixPct'], 0)}. yüzdeliği (<20 olumlu, >28 olumsuz)"),
        ('Yüksek getirili tahvil farkı', now['hyPct'] < 50, now['hyPct'] > 80, f"%{tr(now['hy'], 2)}, son {years(hy)} yılın {tr(now['hyPct'], 0)}. yüzdeliği (<50 olumlu, >80 olumsuz)"),
        ('12 ay sonra resesyonda olma olasılığı (getiri eğrisi)', now['recessionProb'] < 30, now['recessionProb'] > 50, f"%{tr(now['recessionProb'], 0)}; 10 yıl − 3 ay farkı {tr(now['spread'], 2)} puan (<30 olumlu, >50 olumsuz)"),
        ('Sahm göstergesi', sahm is not None and sahm < 0.3, sahm is not None and sahm >= 0.5, f"{tr(sahm, 2)} (<0,3 olumlu, ≥0,5 resesyon sinyali)" if sahm is not None else 'veri yok'),
    ]
    signals = [{'name': n, 'signal': 1 if good else -1 if bad else 0, 'detail': d} for n, good, bad, d in rules]
    score = sum(s['signal'] for s in signals)
    label = 'Risk iştahı' if score >= 3 else 'Riskten kaçış' if score <= -2 else 'Karışık, temkinli'
    save('regime.json', {**envelope(as_of=last.date(), sources=['FRED (T10Y3M, VIXCLS, BAMLH0A0HYM2, SAHMREALTIME)', 'Yahoo kapanışlar (SPY, S&P 500 üyeleri)'],
                                    coverage={'signals': len(signals)}, methodology='regime@1', shared=True,
                                    limitations=['Kural tabanlı özet; tahmin değildir. Resesyon olasılığı Estrella-Mishkin (1996) probit katsayılarıyla.']),
                         'generated': now_iso(), 'now': now, 'signals': signals, 'score': score, 'label': label,
                         'probit': {'a': PROBIT_A, 'b': PROBIT_B, 'source': 'Estrella ve Mishkin (1996), New York Fed getiri eğrisi modeli'},
                         'recession': {'d': [d.date().isoformat() for d in prob.index], 'v': [round(float(v), 1) for v in prob.values]},
                         'breadth': {'d': [d.date().isoformat() for d in breadth.index], 'v': [round(float(v), 1) for v in breadth.values]}})
    print(f'{len(out)} risk records, {len(rets)} return series, regime {label} ({score}), recession {now["recessionProb"]}%, breadth {now["breadth"]}%')


if __name__ == '__main__':
    main()
