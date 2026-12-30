"""How shares did after the smart money breaks the list's filters show (run by hand; prints a table, writes nothing).

A break is the first close beyond the last swing high or low, known ten sessions after its bar (the rule of smc.py). Bought
at the close of the next session; excess over the mean of all members for the same sessions, dividends included, before
costs. Today's members only: companies that left the index are missing, which favours every group alike but not equally.
`rastgele` is a placebo of random share-days. Downloads six years of daily bars.   python3 research/smc-study.py
"""
import numpy as np
import pandas as pd

import price_checks
from backtest import nw_t
from common import load
from prices import download

SWING, HOLD, SPLIT = 10, (1, 5, 20), pd.Timestamp('2025-01-01')


def first_beyond(beyond, pivot):
    """The first close beyond each pivot."""
    new = (pivot != pivot.shift(1)).cumsum()
    return pd.DataFrame({c: beyond[c] & (beyond[c].groupby(new[c]).cumsum() == 1) for c in beyond})


def study(total, close, high, low):
    """Lines of the table from total-return closes and the traded high, low and close."""
    returns = total.pct_change(fill_method=None)
    excess = returns.sub(returns.mean(axis=1), axis=0)
    window = 2 * SWING + 1
    top = high.where(high == high.rolling(window, center=True).max()).shift(SWING).ffill()
    bottom = low.where(low == low.rolling(window, center=True).min()).shift(SWING).ffill()
    chance = pd.DataFrame(np.random.default_rng(1).random(close.shape) < .02, close.index, close.columns) & close.notna()
    for name, event in (('yukarı kırılım', first_beyond(close > top, top)), ('aşağı kırılım', first_beyond(close < bottom, bottom)), ('rastgele', chance)):
        event = event.copy()
        event.iloc[:252] = False
        yield f'{name}: {int(event.sum().sum())} olay'
        for hold in HOLD:
            after = sum(excess.shift(-1 - k) for k in range(1, hold + 1)).where(event)
            values, daily = after.stack(), after.mean(axis=1).dropna()
            when = values.index.get_level_values(0)
            yield (f'   {hold:2d} seans: ortalama {values.mean():+.2%}, ortanca {values.median():+.2%}, NW t {nw_t(daily.to_numpy(), max(1, hold)):+.2f}'
                   f' · 2025 öncesi {values[when < SPLIT].mean():+.2%}, sonrası {values[when >= SPLIT].mean():+.2%}')


def main():
    members = [m['yahoo'] for m in load('universe.json')['members']]
    total, volume, close, _, ohl = download(members, '6y')
    companies, _ = price_checks.find(total, volume=volume)
    total = price_checks.trim(total, price_checks.since(companies, total.index))
    kept = total.notna()
    print(f'{kept.any().sum()} üye, {total.index[0].date()} – {total.index[-1].date()}')
    for line in study(total, close.where(kept), ohl['High'].where(kept), ohl['Low'].where(kept)):
        print(line)


if __name__ == '__main__':
    main()
