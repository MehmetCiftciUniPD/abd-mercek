"""Execution assumptions of the ABD backtests (master prompt §11).

Timing: a signal computed from a session's closing prices is executed at the close of the next
trading session (ENTRY_LAG = 1), or, when the share has no price that session, at its first close within
ENTRY_WAIT sessions. Trading at the very close that produced the signal would use a price
nobody could still get; for a monthly rule the signal is the month-end close and the trade the close of
the first session of the next month.

Costs are assumptions, not observed fills. Per unit of traded value (one buy or one sell):
  low   0.03%  commission-free retail account, large-cap S&P 500 half-spread
  base  0.10%  half-spread plus slippage on a close order, including the less liquid members
  high  0.25%  wide spreads (2020, 2022 stress), market impact of a larger account
`turnover` in the backtest is the traded share of the portfolio at a rebalance (sum of |weight change|,
so selling 10% and buying 10% is 0.2); the cost is turnover x the per-side rate. Short selling is not
used by these rules, so no borrow cost applies.

Capacity: the equal-weight portfolio size (USD) at which the least liquid holding would be PARTICIPATION
of its average daily traded value over the ADV_DAYS sessions up to the decision date (never later
liquidity). Above it, fills would move the price and the results overstate what is achievable.
Traded value is the split- and dividend-adjusted close times the split-adjusted volume, so older values
are slightly understated (by the dividends paid since): the capacity is conservative.
"""
import numpy as np
import pandas as pd

ENTRY_LAG = 1
ENTRY_WAIT = 5        # sessions a trade may wait for a share without a price on the entry session
DELIST_CONFIRM = 21   # sessions without a price, up to the end of the data, before a series counts as ended
SCENARIOS = {'low': 0.0003, 'base': 0.001, 'high': 0.0025}
PARTICIPATION = 0.10
ADV_DAYS = 60
ADV_MIN_DAYS = 40


def cost(turnover, scenario='base'):
    """Cost of a rebalance that trades `turnover` (sum of |weight change|) of the portfolio."""
    return SCENARIOS[scenario] * turnover


def next_session(px, labels, lag=ENTRY_LAG, wait=ENTRY_WAIT):
    """Prices `lag` trading sessions after the last session of each month in `labels` (month-end labels).
    A share without a price that session (a halt or a data gap) trades at its first price within `wait`
    sessions from it, never at an earlier one; none by then, or a month with no later session in px (the last
    one), is NaN."""
    days = px.index
    px = px.bfill(limit=wait - 1) if wait > 1 else px
    last = days.to_series().groupby(days.to_period('M')).max()
    out = pd.DataFrame(np.nan, index=labels, columns=px.columns)
    for label in labels:
        d = last.get(label.to_period('M'))
        if d is None:
            continue
        pos = days.get_loc(d) + lag
        if pos < len(days):
            out.loc[label] = px.iloc[pos].to_numpy()
    return out


def delisting_exit(px, labels, entry, lag=ENTRY_LAG):
    """`entry` (next_session prices) with a delisting exit: for the first label whose trade session comes after
    a share's last price (an acquisition or delisting between two rebalances), the share's last close instead
    of NaN, so a holding's final month counts its return up to the last trade instead of being left out.
    A halt or a gap (later prices exist) stays NaN. The last close stands in for the cash a holder got: close
    to the deal price for an acquisition, higher than the recovery in a failure (Shumway 1997). A series that
    stops within DELIST_CONFIRM sessions of the end of the data may be a halt: left unknown until it is older."""
    days = px.index
    last = days.to_series().groupby(days.to_period('M')).max()
    sessions = []
    for label in labels:
        d = last.get(label.to_period('M'))
        pos = days.get_loc(d) + lag if d is not None else None
        sessions.append(days[pos] if pos is not None and pos < len(days) else None)
    out = entry.copy()
    for c in px.columns:
        end = px[c].last_valid_index()
        if end is None or days.get_loc(end) > len(days) - 1 - DELIST_CONFIRM:
            continue
        for label, s in zip(labels, sessions):
            if s is not None and s > end:
                if pd.isna(out.at[label, c]):
                    out.at[label, c] = px.at[end, c]
                break
    return out


def adv(dollar_volume, labels):
    """Average daily traded value over the ADV_DAYS sessions up to each month end in `labels` (at least
    ADV_MIN_DAYS sessions with a value, else NaN)."""
    roll = dollar_volume.rolling(ADV_DAYS, min_periods=ADV_MIN_DAYS).mean()
    return roll.resample('ME').last().reindex(labels)


def capacity(advs, participation=PARTICIPATION):
    """Equal-weight portfolio size (same unit as advs) before the least liquid holding exceeds `participation`
    of its ADV. None when a holding's ADV is unknown (it could be the least liquid one)."""
    advs = list(advs)
    if not advs or any(a is None or not np.isfinite(a) or a <= 0 for a in advs):
        return None
    return len(advs) * min(advs) * participation
