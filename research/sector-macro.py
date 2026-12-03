"""Macro sensitivities of the S&P 500 sector ETFs (weekly, last five years).

For each SPDR sector ETF, the weekly return is regressed on the same week's
  mkt   SPY return (the market),
  y10   change in the 10-year Treasury yield, percentage points (FRED DGS10),
  vix   change in the VIX, points (FRED VIXCLS),
  oil   WTI crude return (FRED DCOILWTICO),
  usd   broad dollar index return (FRED DTWEXBGS).
Changes, not levels, so trending series do not create spurious regressions. With SPY in the model
the macro coefficients are the sector's response beyond the market's own move.

Weeks: Friday closes of complete weeks only (common.weekly); a week missing any input is dropped,
never filled. Standard errors are Newey-West (HAC, 4 lags). Benjamini-Hochberg q-values are computed
over all macro coefficients (sectors x 4). Each model is also fitted on the two halves of the window
to show stability. These are past co-movements, not forecasts or causal effects.
Writes data/sector-macro.json (data contract). S&P 500 universe only.
"""
import numpy as np
import pandas as pd
import statsmodels.api as sm

from common import CACHE, clean, load, now_iso, save, envelope, weekly

SECTORS = {'XLK': 'Teknoloji', 'XLF': 'Finans', 'XLV': 'Sağlık', 'XLY': 'Tüketici (döngüsel)', 'XLP': 'Tüketici (temel)',
           'XLE': 'Enerji', 'XLI': 'Sanayi', 'XLB': 'Hammadde', 'XLU': 'Kamu hizmetleri', 'XLRE': 'Gayrimenkul', 'XLC': 'İletişim'}
FACTORS = {'mkt': ('SPY getirisi', '%1 SPY'), 'y10': ('10 yıl faiz değişimi', '+1 puan'), 'vix': ('VIX değişimi', '+1 puan'),
           'oil': ('WTI petrol getirisi', '+%10'), 'usd': ('Dolar endeksi getirisi', '+%1')}
# Coefficients are reported per these shocks: return response (decimal) to the shock in the second label.
SCALE = {'mkt': 0.01, 'y10': 1.0, 'vix': 1.0, 'oil': 0.10, 'usd': 0.01}
YEARS = 5
MIN_WEEKS = 150
LAGS = 4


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


def macro_weekly(series):
    """Weekly levels of a macro.json series (its 'h' history, Friday-sampled) as a Series. A point labelled after
    the series' last observation (`date`) is a partial week from an older macro.json and is dropped."""
    s = pd.Series(series['h']['v'], index=pd.to_datetime(series['h']['d']), dtype=float).dropna()
    last = series.get('date')
    return s[s.index <= pd.Timestamp(last)] if last else s


def design(close, macro):
    """Weekly frame of sector returns and factors, complete rows only."""
    wk, unfinished = weekly(close[['SPY', *SECTORS]])
    if unfinished:
        wk = wk.iloc[:-1]
    rets = wk.pct_change(fill_method=None)
    lv = pd.DataFrame({k: macro_weekly(macro[sid]) for k, sid in (('y10', 'DGS10'), ('vix', 'VIXCLS'), ('oil', 'DCOILWTICO'), ('usd', 'DTWEXBGS'))})
    f = pd.DataFrame({'y10': lv['y10'].diff(), 'vix': lv['vix'].diff(), 'oil': lv['oil'].pct_change(fill_method=None), 'usd': lv['usd'].pct_change(fill_method=None)})
    df = rets.rename(columns={'SPY': 'mkt'}).join(f, how='inner')
    df = df[df.index > df.index[-1] - pd.Timedelta(days=365 * YEARS)] if len(df) else df
    return df.replace([np.inf, -np.inf], np.nan)


def fit(df, y):
    cols = list(FACTORS)
    d = df[[y, *cols]].dropna()
    if len(d) < MIN_WEEKS // 2:
        return None
    m = sm.OLS(d[y], sm.add_constant(d[cols])).fit(cov_type='HAC', cov_kwds={'maxlags': LAGS})
    return {'n': int(len(d)), 'r2': float(m.rsquared), 'b': {k: float(m.params[k]) for k in cols},
            't': {k: float(m.tvalues[k]) for k in cols}, 'p': {k: float(m.pvalues[k]) for k in cols},
            'from': d.index[0].date().isoformat(), 'to': d.index[-1].date().isoformat()}


def main():
    close = pd.read_pickle(CACHE / 'close.pkl')
    macro = load('macro.json')['series']
    missing = [s for s in ('SPY', *SECTORS) if s not in close.columns] + [s for s in ('DGS10', 'VIXCLS', 'DCOILWTICO', 'DTWEXBGS') if s not in macro]
    df = design(close[[c for c in ('SPY', *SECTORS) if c in close.columns]], macro) if not missing else None
    out, gaps = {}, {s: 'girdi yok' for s in missing}
    if df is not None and len(df.dropna()) >= MIN_WEEKS:
        mid = df.index[len(df) // 2]
        for s, label in SECTORS.items():
            full = fit(df, s)
            if not full:
                gaps[s] = 'yetersiz hafta'
                continue
            halves = [fit(df[df.index < mid], s), fit(df[df.index >= mid], s)]
            out[s] = {'label': label, 'n': full['n'], 'r2': round(full['r2'], 3), 'coef': {
                k: {'b': clean(full['b'][k] * SCALE[k], 5), 't': clean(full['t'][k], 2), 'p': full['p'][k],
                    'first': clean(halves[0]['b'][k] * SCALE[k], 5) if halves[0] else None,
                    'second': clean(halves[1]['b'][k] * SCALE[k], 5) if halves[1] else None} for k in FACTORS}}
        keys = [(s, k) for s in out for k in FACTORS if k != 'mkt']
        for (s, k), q in zip(keys, bh([out[s]['coef'][k]['p'] for s, k in keys])):
            out[s]['coef'][k]['q'] = round(q, 4)
        for s in out:
            for k in FACTORS:
                out[s]['coef'][k]['p'] = round(out[s]['coef'][k]['p'], 4)
    window = {'from': df.index[0].date().isoformat(), 'to': df.index[-1].date().isoformat(),
              'weeks': max(v['n'] for v in out.values())} if out else None
    meta = envelope(as_of=window['to'] if window else now_iso()[:10],
                    sources=['Yahoo düzeltilmiş kapanışlar (SPDR sektör ETF\'leri, SPY)', 'FRED DGS10, VIXCLS, DCOILWTICO, DTWEXBGS'],
                    coverage={'sectors': len(out), 'weeks': window['weeks'] if window else 0},
                    validation='passed' if len(out) == len(SECTORS) else ('partial' if out else 'failed'), methodology='sector-macro@1',
                    limitations=['Geçmiş eş hareketlerdir; tahmin ya da nedensellik değildir.',
                                 'Makro katsayılar SPY sabit tutulduğunda sektörün ek tepkisidir.',
                                 'Haftalık değişimler; FRED serileri revize edilmiş son değerlerdir (vintage değil).'])
    save('sector-macro.json', {**meta, 'generated': now_iso(), 'window': window, 'lags': LAGS,
                               'factors': {k: {'label': a, 'shock': b} for k, (a, b) in FACTORS.items()},
                               'sectors': out, 'gaps': gaps})
    print(f"{len(out)} sectors, window {window}, significant (q<=0.05): "
          f"{sum(1 for v in out.values() for k, c in v['coef'].items() if k != 'mkt' and c.get('q', 1) <= 0.05)}")


if __name__ == '__main__':
    main()
