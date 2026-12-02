"""Backtest universe: reused tickers and series without prices while a member."""
import numpy as np
import pandas as pd

import backtest


def frame():
    days = pd.bdate_range('2020-01-01', '2021-12-31')
    px = pd.DataFrame(index=days, dtype=float)
    px['OLD'] = 10.0                                   # departed 2020-06, full history: kept
    px['NEW'] = np.where(days >= '2021-03-01', 5.0, np.nan)   # removed 2020-06, series from 2021: another security
    px['STUB'] = np.nan
    px.loc[days[-1], 'STUB'] = 7.0                     # one quote left after the history was deleted
    px['CUR'] = np.where(days >= '2021-03-01', 3.0, np.nan)   # a current member listed in 2021: never "reused"
    return px


def test_reused_tickers_are_dropped_but_stubs_and_current_members_are_not():
    px = frame()
    names = {c: c for c in px.columns}
    removed = {'OLD': '2020-06-15', 'NEW': '2020-06-15', 'STUB': '2020-06-15'}
    assert backtest.foreign_series(px, names, removed, {'CUR'}, px.index[0]) == ['NEW']
    # A series that starts with the frame (download start) is not evidence of reuse.
    assert backtest.foreign_series(px[['OLD']], names, {'OLD': '2018-01-01'}, set(), px.index[0]) == []


def test_unpriced_counts_only_prices_while_a_member():
    me = frame().resample('ME').last()
    members = lambda t: {'OLD', 'STUB', 'GONE'} if t < pd.Timestamp('2020-07-01') else {'CUR'}
    out = backtest.unpriced_members(me, me.index, members, lambda s: s)
    # STUB has a column but no price while a member; GONE has no column; CUR is priced from 2021-03.
    assert out == {'GONE': 'no_series', 'STUB': 'no_price_while_member'}
