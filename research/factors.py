"""Fama-French five factors plus momentum: factor history and per-stock exposures.

Factor returns come from Kenneth French's data library through
pandas-datareader (no key). Each member's daily excess return over the last
three years that the library covers is regressed on Mkt-RF, SMB, HML, RMW,
CMA and MOM (ordinary least squares). The library is published with a lag of
one to two months, so the window ends at the latest factor date, not today.

Writes data/factors.json: factor cumulative returns (weekly) and per-stock
annualized alpha, betas, t-statistics and R².
"""
import numpy as np
import pandas as pd
import pandas_datareader.data as web
import yfinance as yf

from common import CLOSE, CACHE, clean, drop_unfinished, load, now_iso, save, envelope

NAMES = {'Mkt-RF': 'Piyasa', 'SMB': 'Küçük ölçek', 'HML': 'Değer', 'RMW': 'Kârlılık', 'CMA': 'Muhafazakâr yatırım', 'Mom': 'Momentum'}
WINDOW = 756  # about three years of trading days
MIN_OBS = 250


def factor_frame():
    ff5 = web.DataReader('F-F_Research_Data_5_Factors_2x3_daily', 'famafrench', start='2015-01-01')[0]
    mom = web.DataReader('F-F_Momentum_Factor_daily', 'famafrench', start='2015-01-01')[0]
    mom.columns = ['Mom']
    f = ff5.join(mom, how='inner') / 100
    f.index = f.index.to_timestamp() if hasattr(f.index, 'to_timestamp') else pd.to_datetime(f.index)
    return f


def closes():
    path = CLOSE
    if path.exists():
        return pd.read_pickle(path)
    syms = [m['yahoo'] for m in load('universe.json')['members']]
    return drop_unfinished(yf.download(syms, period='6y', auto_adjust=True, progress=False)['Close'])


def main():
    f = factor_frame()
    cols = list(NAMES)
    window = f.iloc[-WINDOW:]
    px = closes()
    rets = px.pct_change(fill_method=None).reindex(window.index)
    X = np.column_stack([np.ones(len(window)), window[cols].values])
    out, gaps = {}, []
    for m in load('universe.json')['members']:
        y = m['yahoo']
        if y not in rets:
            gaps.append({'symbol': m['symbol'], 'reason': 'fiyat yok'})
            continue
        ex = rets[y] - window['RF']
        mask = ex.notna().values
        if mask.sum() < MIN_OBS:
            gaps.append({'symbol': m['symbol'], 'reason': f'{int(mask.sum())} gün; en az {MIN_OBS} gerekir'})
            continue
        Xm, ym = X[mask], ex.values[mask]
        beta, *_ = np.linalg.lstsq(Xm, ym, rcond=None)
        resid = ym - Xm @ beta
        dof = len(ym) - Xm.shape[1]
        s2 = resid @ resid / dof
        se = np.sqrt(np.diag(s2 * np.linalg.inv(Xm.T @ Xm)))
        r2 = 1 - resid.var() / ym.var()
        rec = {'n': int(mask.sum()), 'alpha': clean(beta[0] * 252, 4), 'alphaT': clean(beta[0] / se[0], 2), 'r2': clean(r2, 3),
               'resVol': clean(resid.std() * np.sqrt(252), 4)}
        for i, c in enumerate(cols, 1):
            rec[c] = clean(beta[i], 3)
            rec[c + 'T'] = clean(beta[i] / se[i], 1)
        out[m['symbol']] = rec
    weekly = (1 + f[cols + ['RF']]).cumprod().resample('W-FRI').last()
    weekly = weekly[weekly.index >= weekly.index[-1] - pd.Timedelta(days=365 * 5)]
    weekly = weekly / weekly.iloc[0]
    perf = {}
    for c in cols:
        s = f[c]
        perf[c] = {'name': NAMES[c], 'm1': clean((1 + s.iloc[-21:]).prod() - 1, 4), 'y1': clean((1 + s.iloc[-252:]).prod() - 1, 4),
                   'y5': clean((1 + s.iloc[-1260:]).prod() - 1, 4), 'h': [round(float(v), 4) for v in weekly[c].values]}
    save('factors.json', {**envelope(as_of=window.index[-1].date(), sources=['Kenneth R. French Data Library (pandas-datareader)', 'Yahoo düzeltilmiş kapanışlar'],
                                     coverage={'companies': len(out), 'gaps': len(gaps), 'factors': len(perf)}, methodology='factors@1',
                                     limitations=['Faktör yüklemeleri geçmiş günlük getirilerden OLS; French verisi birkaç hafta gecikmeli yayımlanır.']),
                          'source': 'Kenneth R. French Data Library (F-F 5 faktör 2x3 ve momentum, günlük) / pandas-datareader',
                          'retrieved': now_iso(), 'window': {'start': window.index[0].date().isoformat(), 'end': window.index[-1].date().isoformat()},
                          'names': NAMES, 'factors': perf, 'dates': [d.date().isoformat() for d in weekly.index],
                          'companies': out, 'gaps': gaps})
    print(f'{len(out)} regressions, {len(gaps)} gaps, window ends {window.index[-1].date()}')


if __name__ == '__main__':
    main()
