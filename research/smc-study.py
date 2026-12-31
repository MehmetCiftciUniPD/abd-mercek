"""How shares did after the smart money events the list's filters show (run by hand; prints a table, writes nothing).

The events come from smc.structure(), the code the site itself reads: a break of the last swing high or low (BOS), one against the
trend before it (CHoCH), and a sweep (a bar beyond the level that closes back inside; the first of a level). Bought at the close of
the next session; excess over the mean of all members for the same sessions, dividends included, before costs. Today's members only:
companies that left the index are missing, which favours every group alike but not equally. `rastgele` is a placebo of random
share-days. q: Benjamini-Hochberg over the events and holding periods, the placebo left out. The site reads the last year only, so a
share's first break there can be named otherwise. Downloads six years of daily bars.   python3 research/smc-study.py
(MERCEK_UNIVERSE=nasdaq for the other list.)
"""
import numpy as np
import pandas as pd

import price_checks
import smc
from backtest import bh, nw_t, p_two
from common import load
from prices import download

HOLD, SPLIT, WARM_UP = (1, 5, 20), pd.Timestamp('2025-01-01'), 252
NAMES = {('BOS', 1): 'yukarı BOS', ('CHoCH', 1): 'yukarı CHoCH', ('S', 1): 'dip süpürmesi',
         ('BOS', -1): 'aşağı BOS', ('CHoCH', -1): 'aşağı CHoCH', ('S', -1): 'tepe süpürmesi'}


def found(close, high, low):
    """{event name: table of True beside the prices} by the site's own rules; a bar without all three prices is left out whole."""
    out = {name: pd.DataFrame(False, close.index, close.columns) for name in NAMES.values()}
    for code in close.columns:
        bars = pd.concat([high[code], low[code], close[code]], axis=1).dropna()
        if len(bars) < smc.MIN_BARS:
            continue
        day = list(bars.index)
        events, _, _, _, sweeps, _ = smc.structure(day, *(bars.iloc[:, k].tolist() for k in range(3)))
        hits = [(NAMES[e['k'], e['dir']], e['d']) for e in events]
        seen = set()
        for way, t, pivot in sweeps:
            if (way, pivot[1]) not in seen:
                seen.add((way, pivot[1]))
                hits.append((NAMES['S', way], day[t]))
        for name in out:
            days = [d for n, d in hits if n == name]
            if days:
                out[name].loc[days, code] = True
    return out


def study(total, close, high, low):
    """Rows (event, sessions held, count, mean, median, mean before 2025, mean since, NW t) from total-return closes and the traded bars."""
    returns = total.pct_change(fill_method=None)
    excess = returns.sub(returns.mean(axis=1), axis=0)
    after = {hold: sum(excess.shift(-1 - k) for k in range(1, hold + 1)) for hold in HOLD}
    chance = pd.DataFrame(np.random.default_rng(1).random(close.shape) < .02, close.index, close.columns) & close.notna()
    rows = []
    for name, event in {**found(close, high, low), 'rastgele': chance}.items():
        event = event.copy()
        event.iloc[:WARM_UP] = False
        for hold in HOLD:
            values = after[hold].where(event)
            flat, daily = values.stack().dropna(), values.mean(axis=1).dropna()
            when = flat.index.get_level_values(0)
            rows.append((name, hold, len(flat), flat.mean(), flat.median(), flat[when < SPLIT].mean(), flat[when >= SPLIT].mean(), nw_t(daily.to_numpy(), max(1, hold))))
    return rows


def main():
    members = [m['yahoo'] for m in load('universe.json')['members']]
    total, volume, close, _, ohl = download(members, '6y')
    companies, _ = price_checks.find(total, volume=volume)
    total = price_checks.trim(total, price_checks.since(companies, total.index))
    kept = total.notna()
    print(f'{kept.any().sum()} üye, {total.index[0].date()} – {total.index[-1].date()}')
    rows = study(total, close.where(kept), ohl['High'].where(kept), ohl['Low'].where(kept))
    q = iter(bh([p_two(r[-1]) for r in rows if r[0] != 'rastgele']))
    print(f'{"olay":15s} seans   sayı  ortalama  ortanca  2025 öncesi  sonrası   NW t      q')
    for name, hold, n, mean, median, early, late, t in rows:
        print(f'{name:15s} {hold:5d} {n:6d}  {mean:+8.2%} {median:+8.2%}  {early:+11.2%} {late:+8.2%} {t:+6.2f}' + ('' if name == 'rastgele' else f' {next(q):6.3f}'))


if __name__ == '__main__':
    main()
