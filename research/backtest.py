"""Monthly-rebalanced factor strategy backtests on the S&P 500 members of each date.

Only price-based rules are tested, because they can be formed with the data
known at each month end (no look-ahead). Fundamental scores exist only as a
current snapshot, so they are not backtested.

Universe: at each month end, the companies that were index members that day
(membership.py: today's members by their addition date, plus names that left the
index, from Wikipedia's dated changes). Names that left the index are included
when Yahoo still has their prices; many acquired companies have none, and the
monthly share of members with a price is reported (`coverage`), with the list of
missing names. The same rules on today's members are kept as a comparison
(`currentMembers`), which shows how much survivorship and look-ahead flatter them.

Costs: 10 basis points per unit of one-way turnover at each rebalance.

Usable prices: a former member counts as priced only if it has a month-end price in a month
it was a member. A departed name whose Yahoo series starts after its removal (later than the
download start) is another security under a reused symbol (e.g. SBNY, INFO, ANSS); that series is
dropped. Names whose series holds only a quote or two (Yahoo deleted the history) are therefore
listed as unpriced with the acquired names.

Delisting returns: a share whose prices end between two trade sessions (an acquisition or
delisting during the month) exits at its last close (`execution.delisting_exit`), so the month
counts its return up to the last trade; a halt (prices resume later) is not a delisting.
Missing returns: a holding whose next-month return is still unknown (a data gap) is not counted
as 0%. Its weight is spread over the holdings with a known return, and the number of such
position-months is reported per strategy (`missingReturns`).
Cash earns the 3-month Treasury yield (FRED DGS3MO).
"""
import math
import re

import numpy as np
import pandas as pd

import membership
import contract
import price_checks
import execution
from common import CACHE, DOLLAR_VOLUME, clean, load, now_iso, save

N = 50
COST = execution.SCENARIOS['base']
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
    dd = v / v.cummax().clip(lower=1) - 1      # the money put in is the first peak
    joined = pd.concat([r, bench], axis=1).dropna()
    beta = joined.iloc[:, 0].cov(joined.iloc[:, 1]) / joined.iloc[:, 1].var()
    return {'cagr': clean(v.iloc[-1] ** (1 / years) - 1, 4), 'vol': clean(r.std() * np.sqrt(12), 4),
            'sharpe': clean(ex.mean() / r.std() * np.sqrt(12), 2) if r.std() else None, 'mdd': clean(dd.min(), 4),
            'best': clean(r.max(), 4), 'worst': clean(r.min(), 4), 'beta': clean(beta, 2),
            'beatSpy': clean((lambda d: (d > 1e-9).sum() / max((d.abs() > 1e-9).sum(), 1))(joined.iloc[:, 0] - joined.iloc[:, 1]), 3), 'total': clean(v.iloc[-1] - 1, 4)}


def nw_t(x, lags=3):
    """Newey-West (Bartlett) t of a mean; None when too short or flat."""
    x = np.asarray(x, float)
    n = len(x)
    if n < 12:
        return None
    u = x - x.mean()
    s = u @ u / n
    for l in range(1, lags + 1):
        s += 2 * (1 - l / (lags + 1)) * (u[l:] @ u[:-l]) / n
    return float(x.mean() / np.sqrt(s / n)) if s > 0 else None


def p_two(t):
    return math.erfc(abs(t) / math.sqrt(2)) if t is not None else None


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


def classify(recs, q_max=0.05, min_months=24):
    """Research class (master prompt §14) with a real holdout: a rule is chosen on the first half of the window
    (BH q over all rules' NW t of the monthly excess over SPY) and confirmed on the second half (the same sign
    at BH q <= q_max among the chosen ones); robust when doubled costs keep the sign over the whole window.
    Not chosen: in-sample tested if the full-window q passes, else exploratory. recs: dicts with '_ex' (monthly
    excess array), '_high' (with doubled costs) and 'q' (full window); sets 'class' and 'halves' q/t."""
    for r in recs:
        ex = r['_ex']
        h = len(ex) // 2
        r['halves'][0]['t'], r['halves'][1]['t'] = clean(nw_t(ex[:h]), 2), clean(nw_t(ex[h:]), 2)
    early = [r for r in recs if r['halves'][0]['t'] is not None]
    for r, q in zip(early, bh([p_two(r['halves'][0]['t']) for r in early])):
        r['halves'][0]['q'] = round(q, 4)
    chosen = [r for r in early if r['halves'][0]['q'] <= q_max and r['halves'][1]['t'] is not None]
    for r, q in zip(chosen, bh([p_two(r['halves'][1]['t']) for r in chosen])):
        r['halves'][1]['q'] = round(q, 4)
    ids = {id(r) for r in chosen}
    for r in recs:
        if len(r['_ex']) < min_months:
            r['class'] = 'Insufficient data'
        elif id(r) not in ids:
            r['class'] = 'In-sample tested' if r.get('q') is not None and r['q'] <= q_max else 'Exploratory'
        else:
            sign = 1 if r['halves'][0]['t'] > 0 else -1
            late = r['halves'][1]
            if sign * late['t'] <= 0 or late.get('q') is None or late['q'] > q_max:
                r['class'] = 'In-sample tested'
            else:
                r['class'] = 'Robustness tested' if sign * r['_high'].mean() > 0 else 'Out-of-sample tested'


def foreign_series(px, names, removed_on, current, start, min_obs=20):
    """Columns of departed names whose series begins after their removal date and after `start`
    (the frame's first day) and runs for at least `min_obs` days: the symbol now trades as a
    different security. A shorter stub is a lone quote left after Yahoo deleted the history."""
    out = []
    for col in px.columns:
        sym = names.get(col)
        rem = removed_on.get(sym)
        first = px[col].first_valid_index()
        if col in current or not rem or first is None:
            continue
        if first > start + pd.Timedelta(days=7) and first.date().isoformat() > rem and px[col].count() >= min_obs:
            out.append(col)
    return sorted(out)


def check_departed(px, cols, names, removed_on, spy, lookup=price_checks.recorded_splits, volume=None):
    """Departed names' daily series run through price_checks (the current members' cache already is, in prices.py).
    Only the membership window counts. A name is a member at month end t only when t is before its removal date, so
    the last close a holding needs is the removal month's last close; the check sees the series up to the first
    trading day after that month (a spike on the last needed close needs the next one), and nothing later, so
    neither a post-removal move nor a later security under the same ticker can cut a member's history.
    Returns (px with flagged series starting after their last flag, {ticker: flags and start})."""
    if not cols:
        return px, {}
    d = px[cols].copy()
    for c in cols:
        rem = removed_on.get(names.get(c))
        if rem:
            month_end = pd.Timestamp(rem) + pd.offsets.MonthEnd(0)
            after = d.index[d.index > month_end]
            if len(after):
                d.loc[d.index > after[0], c] = np.nan
    frame = pd.concat([d, spy.rename('SPY').reindex(d.index)], axis=1)
    # share volume: traded value / close, so a bad close does not inflate the volume test
    vol = (volume.reindex(index=frame.index, columns=frame.columns) / frame) if volume is not None else None
    flags, _ = price_checks.find(frame, volume=vol)
    flags.pop('SPY', None)
    jumps = [t for t, items in flags.items() if any(x['kind'] == 'split_like' for x in items)]
    if jumps:
        flags, _ = price_checks.find(frame, lookup(jumps), vol)
        flags.pop('SPY', None)
    starts = price_checks.since(flags, d.index)
    out = px.copy()
    for t, first in starts.items():
        if first is None:
            out[t] = np.nan
        else:
            out.loc[out.index < first, t] = np.nan
    report = {names.get(t, t): {'cut': t in starts, 'since': (price_checks.day(starts[t]) if starts.get(t) is not None else None),
                                'flags': items} for t, items in flags.items()}
    return out, report


def unpriced_members(me, formation, members_on, yahoo):
    """Members during the formation months that never had a month-end price while a member,
    with the reason: 'no_series' (no Yahoo column) or 'no_price_while_member'."""
    window, priced = set(), set()
    for t in formation:
        mem = members_on(t)
        window |= mem
        for s in mem:
            y = yahoo(s)
            if y in me.columns and pd.notna(me.at[t, y]):
                priced.add(s)
    return {s: ('no_series' if yahoo(s) not in me.columns else 'no_price_while_member') for s in sorted(window - priced)}


def simulate(me, monthly, vol, spy_me, spy_ma, rf, universe, held=None, spy_held=None, liq=None):
    """Monthly loop, before costs. universe(t) -> set of Yahoo symbols eligible at month end t.
    Signals use the closes up to month end t. held: the return of each share from its entry after t to its
    entry after the next month end (execution.next_session); None trades at the signal's own closes (the old
    timing, kept as a comparison). liq: average daily traded value at each month end (execution.adv) for the
    capacity of each portfolio; None skips it. Returns gross monthly returns, turnover (sum of |weight change|),
    missing position-months, coverage, the months and the capacity and median holding ADV per month."""
    held = monthly if held is None else held
    spy_held = spy_me.pct_change(fill_method=None) if spy_held is None else spy_held
    dates = me.index
    start = 13  # first formation month with 12 months of history
    results = {k: [] for k, _, _ in STRATS}
    holdings, turnover = {}, {k: [] for k, _, _ in STRATS}
    cap, liq_med = {k: [] for k, _, _ in STRATS}, {k: [] for k, _, _ in STRATS}
    missing = {k: 0 for k, _, _ in STRATS}
    prev_w = {k: pd.Series(dtype=float) for k, _, _ in STRATS}
    coverage = []
    for i in range(start, len(dates) - 1):
        t, nxt = dates[i], dates[i + 1]
        names = universe(t)
        cols = [c for c in me.columns if c in names]
        live = me.loc[t, cols].notna() & me.loc[dates[i - 12], cols].notna()
        live = live[live].index
        coverage.append((len(live), len(names)))
        mom = (me.loc[dates[i - 1], live] / me.loc[dates[i - 12], live] - 1).dropna()
        lv = vol.loc[t, live].dropna()
        rev = monthly.loc[t, live].dropna()
        picks = {
            'ew': list(mom.index),
            'mom': list(mom.nlargest(N).index),
            'lowvol': list(lv.nsmallest(N).index),
            'momlv': list((mom.rank(ascending=False).add(lv.rank(), fill_value=np.nan)).dropna().nsmallest(N).index),
            'rev': list(rev.nsmallest(N).index),
        }
        nr = held.loc[nxt]
        for k, sel in picks.items():
            w = pd.Series(1 / len(sel), index=sel)
            to = w.subtract(prev_w[k], fill_value=0).abs().sum()
            ret = nr.reindex(sel)
            known = ret.notna()
            missing[k] += int((~known).sum())
            wk = w[known] / w[known].sum() if known.any() else w[known]
            results[k].append((ret[known] * wk).sum()); turnover[k].append(to)
            if liq is not None:
                a = liq.loc[t].reindex(sel)
                cap[k].append(execution.capacity(a.tolist()))
                liq_med[k].append(float(a.median()) if a.notna().any() else None)
            # drift weights to the next month end for the next turnover estimate (unknown returns: unchanged)
            g = w * (1 + ret.where(known, 0.0))
            prev_w[k] = g / g.sum()
            holdings[k] = sel
        spy_r = spy_held.loc[nxt]
        results['spy'].append(spy_r); turnover['spy'].append(0)
        on = spy_me.loc[t] > spy_ma.loc[t]
        was = turnover['trend'] and results.get('_trend_on', [None])[-1]
        to = 0 if not turnover['trend'] else (1.0 if on != was else 0)
        results.setdefault('_trend_on', []).append(on)
        # cash earns the yield known at formation (month t), not the next month's average
        results['trend'].append(spy_r if on else rf.loc[t]); turnover['trend'].append(to)
    return results, holdings, turnover, missing, coverage, dates[start + 1:], {'capacity': cap, 'advMedian': liq_med}


def liquidity(px, labels):
    """Average daily traded value (USD) at each month end, on the days whose price is used (a share's price-checked
    or reused-ticker days are left out the same way); None when prices.py / membership.py wrote no volume yet."""
    frames = [pd.read_pickle(f) for f in (DOLLAR_VOLUME, membership.DEPARTED_VOLUME) if f.exists()]
    if not frames or not DOLLAR_VOLUME.exists():
        return None
    dv = frames[0]
    if len(frames) > 1:
        dv = pd.concat([dv, frames[1][[c for c in frames[1].columns if c not in dv.columns]]], axis=1, sort=True)
    dv = dv.reindex(index=px.index, columns=px.columns).astype(float).where(px.notna())
    return execution.adv(dv, labels)


def pct(x):
    return f'{x * 100:.2f}'.rstrip('0').rstrip('.').replace('.', ',')


def net(gross, turnover, scenario='base'):
    return np.asarray(gross, dtype=float) - execution.cost(np.asarray(turnover, dtype=float), scenario)


def capacity_summary(caps, advs):
    """Capacity over the rebalances (USD million): the latest, the median and the lowest, over the months
    where every holding had a known ADV."""
    known = [c for c in caps if c is not None]
    if not known:
        return None
    m = 1e6
    return {'last': clean(caps[-1] / m, 1) if caps[-1] is not None else None, 'median': clean(np.median(known) / m, 1),
            'min': clean(min(known) / m, 1), 'months': len(known), 'of': len(caps),
            'advMedianLast': clean(advs[-1] / m, 1) if advs and advs[-1] is not None else None}


def main():
    close = pd.read_pickle(CACHE / 'close.pkl')
    current = load('universe.json')['members']
    record = load('membership.json')
    departed = pd.read_pickle(membership.DEPARTED) if membership.DEPARTED.exists() else pd.DataFrame()
    extra = [c for c in departed.columns if c not in close.columns]
    px_all = pd.concat([close, departed[extra]], axis=1, sort=True) if extra else close
    members = {m['yahoo']: m['symbol'] for m in current if m['yahoo'] in close}
    names = {**{d['yahoo']: d['symbol'] for d in (record or {}).get('departed', [])}, **members}
    removed_on = {c['removed']: c['date'] for c in (record or {}).get('changes', []) if c.get('removed') and not c.get('rename')}
    reused = foreign_series(px_all[[c for c in px_all.columns if c in names]], names, removed_on, set(members), px_all.index[0])
    px = px_all.loc[px_all.index >= close.index[0], [c for c in px_all.columns if c in names and c not in reused]]   # same window as the main cache
    dep_vol = pd.read_pickle(membership.DEPARTED_VOLUME) if membership.DEPARTED_VOLUME.exists() else None
    px, departed_checks = check_departed(px, [c for c in px.columns if c not in close.columns], names, removed_on, close['SPY'], volume=dep_vol)
    daily = px.pct_change(fill_method=None)
    me = px.resample('ME').last()
    me = me[me.index <= close.index[-1]]
    # trades happen at the close of the session after each month end; a month end with no later session yet is dropped
    # a share whose prices end between two trade sessions (acquisition, delisting) exits at its last close
    entry = execution.delisting_exit(px, me.index, execution.next_session(px, me.index))
    spy_entry = execution.next_session(close[['SPY']], me.index)['SPY']
    keep = spy_entry.last_valid_index()
    me, entry, spy_entry = me.loc[:keep], entry.loc[:keep], spy_entry.loc[:keep]
    monthly = me.pct_change(fill_method=None)
    held = entry.pct_change(fill_method=None)
    spy_held = spy_entry.pct_change(fill_method=None)
    liq = liquidity(px, me.index)
    vol = daily.rolling(252, min_periods=200).std().resample('ME').last()
    spy = close['SPY']
    spy_me = spy.resample('ME').last().reindex(me.index)
    spy_ma = spy.rolling(200).mean().resample('ME').last().reindex(me.index)
    macro = load('macro.json')['series']['DGS3MO']['h']
    rf = (pd.Series(macro['v'], index=pd.to_datetime(macro['d'])).resample('ME').mean() / 100 / 12).reindex(me.index).ffill().fillna(0)
    today = set(members)
    if record:
        pit = lambda t: {membership.yahoo(s) for s in membership.members_at(t.date(), record, current)}
    else:
        pit = lambda t: today
    gross, holdings, turnover, missing, coverage, idx, liqs = simulate(me, monthly, vol, spy_me, spy_ma, rf, pit, held, spy_held, liq)
    results = {k: net(gross[k], turnover[k]) for k, _, _ in STRATS}
    comp = simulate(me, monthly, vol, spy_me, spy_ma, rf, lambda t: today, held, spy_held)
    comp_net = {k: net(comp[0][k], comp[2][k]) for k, _, _ in STRATS}
    same = simulate(me, monthly, vol, spy_me, spy_ma, rf, pit)     # old timing: traded at the signal's own close
    same_net = {k: net(same[0][k], same[2][k]) for k, _, _ in STRATS}
    # Members during the test window that never had a usable price while a member (reported, never filled in).
    why = unpriced_members(me, me.index[13:-1], lambda t: membership.members_at(t.date(), record, current), membership.yahoo) if record else {}
    unpriced = sorted(why)
    reasons = {c['removed']: (c['date'], c['reason']) for c in (record or {}).get('changes', []) if c['removed']}
    bench = pd.Series(results['spy'], index=idx)
    out = []
    for k, name, desc in STRATS:
        r = pd.Series(results[k], index=idx)
        v = 100 * (1 + r).cumprod()
        dd = v / v.cummax().clip(lower=100) - 1
        rec = {'key': k, 'name': name, 'desc': desc, 'stats': stats(r, rf, bench), 'turnover': clean(np.mean(turnover[k]), 3),
               'missingReturns': missing[k],
               'equity': [round(float(x), 2) for x in v.values], 'drawdown': [round(float(x), 4) for x in dd.values]}
        if k in holdings:
            rec['holdings'] = sorted(names[y] for y in holdings[k]) if k != 'ew' else None
        if k == 'trend':
            rec['inMarket'] = bool(gross['_trend_on'][-1])
        g = stats(pd.Series(gross[k], index=idx), rf, bench)
        rec['gross'] = {x: g[x] for x in ('cagr', 'sharpe')}
        rec['costScenarios'] = {}
        for sc_name in execution.SCENARIOS:
            sn = stats(pd.Series(net(gross[k], turnover[k], sc_name), index=idx), rf, bench)
            rec['costScenarios'][sc_name] = {'cagr': sn['cagr'], 'sharpe': sn['sharpe'],
                                             'annualCost': clean(np.mean(execution.cost(np.array(turnover[k]), sc_name)) * 12, 4)}
        rec['capacity'] = capacity_summary(liqs['capacity'][k], liqs['advMedian'][k]) if k in holdings else None
        sm = stats(pd.Series(same_net[k], index=same[5]), rf, pd.Series(same_net['spy'], index=same[5]))
        rec['sameClose'] = {x: sm[x] for x in ('cagr', 'sharpe')}
        # Same rule on today's members: the gap is the survivorship / look-ahead flattering.
        rc = pd.Series(comp_net[k], index=comp[5])
        sc = stats(rc, rf, pd.Series(comp_net['spy'], index=comp[5]))
        rec['currentMembers'] = {x: sc[x] for x in ('cagr', 'sharpe', 'mdd', 'total')}
        if k != 'spy':
            ex = (r - bench).to_numpy()
            half = len(ex) // 2
            t = nw_t(ex)
            rec['vsSpy'] = {'months': len(ex), 'excess': clean(ex.mean(), 5), 't': clean(t, 2), 'p': p_two(t),
                            'halves': [{'from': idx[0].date().isoformat(), 'excess': clean(ex[:half].mean(), 5)},
                                       {'from': idx[half].date().isoformat(), 'excess': clean(ex[half:].mean(), 5)}],
                            '_ex': ex, '_high': (pd.Series(net(gross[k], turnover[k], 'high'), index=idx) - bench).to_numpy()}
        out.append(rec)
    tested = [x for x in out if x.get('vsSpy') and x['vsSpy']['p'] is not None]
    for x, q in zip(tested, bh([x['vsSpy']['p'] for x in tested])):
        x['vsSpy']['q'] = round(q, 4)
    vs = [x['vsSpy'] for x in out if x.get('vsSpy')]
    classify(vs)
    for v in vs:
        v.pop('_ex'); v.pop('_high')
        v['p'] = round(v['p'], 4) if v['p'] is not None else None
    cov = [a / b for a, b in coverage if b]
    failed = [u for u in unpriced if re.search(r'receivership|bankrupt|FDIC', (reasons.get(u) or (None, ''))[1] or '', re.I)]
    failed_txt = f", batan {', '.join(failed[:-1]) + ' ve ' + failed[-1] if len(failed) > 1 else failed[0]} dahil" if failed else ''
    pit_note = ('Evren her ay sonunda o gün endekste olan şirketlerdir (bugünkü üyeler eklenme tarihlerinden, çıkanlar Wikipedia değişiklik tablosundan). '
                f'Endeksten çıkan şirketler Yahoo fiyatı varsa dahildir; üyelerin ortalama %{np.mean(cov) * 100:.0f} kadarının fiyatı var '
                f'(en düşük %{min(cov) * 100:.0f}). Fiyatı olmayan {len(unpriced)} şirket, çoğu satın alınanlar{failed_txt}, dışarıda kalır: '
                'hayatta kalanlar yanlılığı azaldı ama tamamen kalkmadı, sonuçlar biraz iyi görünebilir.'
                if record else 'Evren bugünkü S&P 500 üyeleridir; endeksten çıkan şirketler yok (hayatta kalanlar yanlılığı). Sonuçlar olduğundan iyi görünür.')
    meta = contract.envelope('US', as_of=idx[-1].date(), sources=['Yahoo Finance (yfinance)', 'Wikipedia S&P 500 değişiklik tablosu', 'FRED DGS3MO'],
                             coverage={'months': len(idx), 'coverageMean': round(float(np.mean(cov)), 3), 'unpricedFormerMembers': len(unpriced),
                                       'reusedTickers': len(reused), 'departedPriceFlags': len(departed_checks)},
                             validation='passed' if record and min(cov) >= 0.9 else 'partial', methodology='backtest@7',
                             limitations=['Fiyatı olmayan eski üyeler dışarıda (hayatta kalanlar yanlılığı azaldı ama kalkmadı).',
                                          'Yalnızca fiyata dayalı kurallar; maliyetler varsayımdır (düşük/temel/yüksek senaryo), gerçekleşmiş işlem maliyeti değildir.'])
    save('backtest.json', {**meta, 'generated': now_iso(), 'dates': [d.date().isoformat() for d in idx], 'start': idx[0].date().isoformat(),
                           'cost': COST, 'n': N, 'strategies': out,
                           'execution': {'entryLag': execution.ENTRY_LAG, 'scenarios': execution.SCENARIOS, 'participation': execution.PARTICIPATION,
                                         'advDays': execution.ADV_DAYS, 'liquidity': liq is not None},
                           'universe': {'pointInTime': bool(record), 'coverageMean': clean(np.mean(cov), 3), 'coverageMin': clean(min(cov), 3),
                                        'membersLast': coverage[-1][1], 'unpriced': [{'symbol': u, 'removed': reasons.get(u, (None, None))[0],
                                                                                      'reason': reasons.get(u, (None, None))[1], 'why': why[u]} for u in unpriced],
                                        'reusedTickers': [names[c] for c in reused],
                                        'priceChecks': departed_checks,
                                        'source': (record or {}).get('source')},
                           'caveats': [pit_note,
                                       'Getiriler temettü ve bölünmeye göre düzeltilmiş kapanışlardan hesaplanır; vergi yoktur.',
                                       'Sinyal ay sonu kapanışıyla hesaplanır, işlem bir sonraki seansın kapanışında yapılır (aynı kapanıştan işlem yapılamaz).',
                                       'İşlem maliyeti varsayımdır: alınan ya da satılan her dolar için temel senaryoda %' + pct(COST)
                                       + f" (düşük %{pct(execution.SCENARIOS['low'])}, yüksek %{pct(execution.SCENARIOS['high'])}). Bu kurallar açığa satış kullanmaz.",
                                       f'Kapasite: eşit ağırlıkla, en az işlem gören hissede pozisyonun karar günündeki {execution.ADV_DAYS} günlük ortalama işlem hacminin '
                                       f'%{execution.PARTICIPATION * 100:.0f} kadarını aşmadığı en büyük portföy. Bunun üstünde fiyat etkisi sonuçları kötüleştirir.',
                                       'Skor kartı ve temel veriler yalnızca bugüne ait olduğu için test edilmez; yalnızca fiyata dayalı kurallar sınanır.']})
    for x in out:
        s = x['stats']
        c = x.get('currentMembers') or {}
        print(f"{x['key']:7} CAGR {s['cagr']:.3f} (bugünkü üyelerle {c.get('cagr')}) Sharpe {s['sharpe']} ({c.get('sharpe')}) MDD {s['mdd']:.3f} turnover {x['turnover']} missing {x['missingReturns']}")
    print(f"coverage mean {np.mean(cov):.3f} min {min(cov):.3f} · unpriced {len(unpriced)} · reused tickers {[names[c] for c in reused]}")


if __name__ == '__main__':
    main()
