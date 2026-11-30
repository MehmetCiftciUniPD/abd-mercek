"""Monthly-rebalanced factor strategy backtests on the current S&P 500 members.

Only price-based rules are tested, because they can be formed with the data
known at each month end (no look-ahead). Fundamental scores exist only as a
current snapshot, so they are not backtested.

Caveat (shown on the site): the universe is today's index membership, so
companies that left the index are missing (survivorship bias); results are
flattered, most of all for the equal-weight and reversal rules.

Costs: 10 basis points per unit of one-way turnover at each rebalance.

Missing returns: a holding whose next-month return is unknown (a data gap;
the universe has no delistings) is not counted as 0%. Its weight is spread
over the holdings with a known return, and the number of such
position-months is reported per strategy (`missingReturns`).
Cash earns the 3-month Treasury yield (FRED DGS3MO).
"""
import numpy as np
import pandas as pd

from common import CACHE, clean, load, now_iso, save

N = 50
COST = 0.001
STRATS = [
    ('spy', 'S&P 500 (SPY)', 'Karşılaştırma ölçütü: endeks fonu, piyasa değeri ağırlıklı.'),
    ('ew', 'Eşit ağırlıklı S&P 500', 'Fiyatı olan tüm üyeler, her ay eşit ağırlığa döndürülür.'),
    ('mom', 'Momentum (12-1 ay), ilk 50', 'Son 12 ayın getirisi (son ay hariç) en yüksek 50 hisse.'),
    ('lowvol', 'Düşük oynaklık, ilk 50', 'Son bir yılın günlük oynaklığı en düşük 50 hisse.'),
    ('momlv', 'Momentum + düşük oynaklık, ilk 50', 'İki sıranın ortalaması en iyi 50 hisse.'),
    ('rev', 'Kısa vadeli dönüş, ilk 50', 'Son bir ayda en çok düşen 50 hisse (ortalamaya dönüş).'),
    ('trend', 'Trend takibi (SPY / nakit)', 'Ay sonunda SPY 200 günlük ortalamasının üstündeyse SPY, değilse 3 aylık hazine bonosu.'),
]


def stats(r, rf, bench):
    v = (1 + r).cumprod()
    years = len(r) / 12
    ex = r - rf.reindex(r.index).fillna(0)
    dd = v / v.cummax() - 1
    joined = pd.concat([r, bench], axis=1).dropna()
    beta = joined.iloc[:, 0].cov(joined.iloc[:, 1]) / joined.iloc[:, 1].var()
    return {'cagr': clean(v.iloc[-1] ** (1 / years) - 1, 4), 'vol': clean(r.std() * np.sqrt(12), 4),
            'sharpe': clean(ex.mean() / r.std() * np.sqrt(12), 2) if r.std() else None, 'mdd': clean(dd.min(), 4),
            'best': clean(r.max(), 4), 'worst': clean(r.min(), 4), 'beta': clean(beta, 2),
            'beatSpy': clean((lambda d: (d > 1e-9).sum() / max((d.abs() > 1e-9).sum(), 1))(joined.iloc[:, 0] - joined.iloc[:, 1]), 3), 'total': clean(v.iloc[-1] - 1, 4)}


def main():
    close = pd.read_pickle(CACHE / 'close.pkl')
    members = {m['yahoo']: m['symbol'] for m in load('universe.json')['members'] if m['yahoo'] in close}
    px = close[list(members)]
    daily = px.pct_change(fill_method=None)
    me = px.resample('ME').last()
    me = me[me.index <= px.index[-1]]
    monthly = me.pct_change(fill_method=None)
    vol = daily.rolling(252, min_periods=200).std().resample('ME').last()
    spy = close['SPY']
    spy_me = spy.resample('ME').last()
    spy_ma = spy.rolling(200).mean().resample('ME').last()
    macro = load('macro.json')['series']['DGS3MO']['h']
    rf = (pd.Series(macro['v'], index=pd.to_datetime(macro['d'])).resample('ME').mean() / 100 / 12).reindex(me.index).ffill().fillna(0)
    dates = me.index
    start = 13  # first formation month with 12 months of history
    results = {k: [] for k, _, _ in STRATS}
    holdings, turnover = {}, {k: [] for k, _, _ in STRATS}
    missing = {k: 0 for k, _, _ in STRATS}
    prev_w = {k: pd.Series(dtype=float) for k, _, _ in STRATS}
    for i in range(start, len(dates) - 1):
        t, nxt = dates[i], dates[i + 1]
        live = me.loc[t].notna() & me.loc[dates[i - 12]].notna()
        mom = (me.loc[dates[i - 1]] / me.loc[dates[i - 12]] - 1)[live]
        lv = vol.loc[t][live].dropna()
        rev = monthly.loc[t][live].dropna()
        picks = {
            'ew': list(mom.index),
            'mom': list(mom.nlargest(N).index),
            'lowvol': list(lv.nsmallest(N).index),
            'momlv': list((mom.rank(ascending=False).add(lv.rank(), fill_value=np.nan)).dropna().nsmallest(N).index),
            'rev': list(rev.nsmallest(N).index),
        }
        nr = monthly.loc[nxt]
        for k, sel in picks.items():
            w = pd.Series(1 / len(sel), index=sel)
            to = w.subtract(prev_w[k], fill_value=0).abs().sum()
            ret = nr.reindex(sel)
            known = ret.notna()
            missing[k] += int((~known).sum())
            wk = w[known] / w[known].sum() if known.any() else w[known]
            r = (ret[known] * wk).sum() - to * COST
            results[k].append(r); turnover[k].append(to)
            # drift weights to the next month end for the next turnover estimate (unknown returns: unchanged)
            g = w * (1 + ret.where(known, 0.0))
            prev_w[k] = g / g.sum()
            holdings[k] = sel
        spy_r = spy_me.loc[nxt] / spy_me.loc[t] - 1
        results['spy'].append(spy_r); turnover['spy'].append(0)
        on = spy_me.loc[t] > spy_ma.loc[t]
        was = turnover['trend'] and results.get('_trend_on', [None])[-1]
        to = 0 if not turnover['trend'] else (1.0 if on != was else 0)
        results.setdefault('_trend_on', []).append(on)
        # cash earns the yield known at formation (month t), not the next month's average
        results['trend'].append((spy_r if on else rf.loc[t]) - to * COST); turnover['trend'].append(to)
    idx = dates[start + 1:]
    bench = pd.Series(results['spy'], index=idx)
    out = []
    for k, name, desc in STRATS:
        r = pd.Series(results[k], index=idx)
        v = 100 * (1 + r).cumprod()
        dd = v / v.cummax() - 1
        rec = {'key': k, 'name': name, 'desc': desc, 'stats': stats(r, rf, bench), 'turnover': clean(np.mean(turnover[k]), 3),
               'missingReturns': missing[k],
               'equity': [round(float(x), 2) for x in v.values], 'drawdown': [round(float(x), 4) for x in dd.values]}
        if k in holdings:
            rec['holdings'] = sorted(members[y] for y in holdings[k]) if k != 'ew' else None
        if k == 'trend':
            rec['inMarket'] = bool(results['_trend_on'][-1])
        out.append(rec)
    save('backtest.json', {'generated': now_iso(), 'dates': [d.date().isoformat() for d in idx], 'start': idx[0].date().isoformat(),
                           'cost': COST, 'n': N, 'strategies': out,
                           'caveats': ['Evren bugünkü S&P 500 üyeleridir; endeksten çıkan şirketler yok (hayatta kalanlar yanlılığı). Sonuçlar olduğundan iyi görünür.',
                                       'Getiriler temettü ve bölünmeye göre düzeltilmiş kapanışlardan hesaplanır; vergi yoktur.',
                                       'İşlem maliyeti: her yeniden dengelemede tek yönlü devir başına %' + f'{COST * 100:.1f}'.replace('.', ',') + '.',
                                       'Skor kartı ve temel veriler yalnızca bugüne ait olduğu için test edilmez; yalnızca fiyata dayalı kurallar sınanır.']})
    for x in out:
        s = x['stats']
        print(f"{x['key']:7} CAGR {s['cagr']:.3f} vol {s['vol']:.3f} Sharpe {s['sharpe']} MDD {s['mdd']:.3f} turnover {x['turnover']}")


if __name__ == '__main__':
    main()
