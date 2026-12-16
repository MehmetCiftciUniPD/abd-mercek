"""prices.keep_history: a history Yahoo dropped is kept from the previous run, never filled."""
import numpy as np
import pandas as pd

import prices


def frames():
    days = pd.bdate_range('2025-01-01', periods=400)
    old = pd.DataFrame({'A': np.linspace(10, 20, 399), 'B': np.linspace(5, 6, 400)[:399]}, index=days[:399])
    new = pd.DataFrame({'A': np.nan, 'B': np.linspace(5, 6, 400)}, index=days)
    return old, new, days


def test_dropped_history_is_kept_and_a_matching_new_close_appended():
    old, new, days = frames()
    new.loc[days[398:], 'A'] = [old['A'].iloc[-1] * 1.002, 21.0]   # Yahoo returns two closes; day 398 matches
    out, kept = prices.keep_history(new, old)
    assert out['A'].iloc[:399].equals(old['A']) and out['A'].iloc[-1] == 21.0
    assert kept == [{'ticker': 'A', 'previous': 399, 'returned': 2, 'last': days[-1].date().isoformat(), 'appended': True}]
    assert out['B'].equals(new['B'])                         # full history: untouched


def test_mismatched_new_close_is_not_spliced_and_nothing_is_filled():
    old, new, days = frames()
    new.loc[days[398:], 'A'] = [old['A'].iloc[-1] * 1.2, 30.0]     # rescaled or another security: no splice
    out, kept = prices.keep_history(new, old)
    assert out['A'].iloc[:399].equals(old['A']) and np.isnan(out['A'].iloc[-1])
    assert kept[0]['appended'] is False and kept[0]['last'] == days[398].date().isoformat()


def test_short_previous_series_and_first_run_are_left_alone():
    old, new, days = frames()
    out, kept = prices.keep_history(new, old.iloc[-100:])     # fewer than KEEP_MIN previous closes
    assert kept == [] and out.equals(new)
    assert prices.keep_history(new, None) == (new, [])


def test_a_series_cut_by_the_price_checks_is_not_restored():
    old, new, days = frames()
    raw = new.copy()
    raw['A'] = list(old['A']) + [old['A'].iloc[-1]]            # Yahoo returned the full history ...
    new = raw.copy()
    new.loc[new.index < days[399], 'A'] = np.nan                # ... and price_checks cut it before the last day
    new.attrs['trimmed'] = {'A': days[399].date().isoformat()}
    out, kept = prices.keep_history(new, old, raw.notna().sum())
    assert kept == [] and out['A'].equals(new['A'])
    del new.attrs['trimmed']                                    # judged on the raw count too: still not a drop
    assert prices.keep_history(new, old, raw.notna().sum())[1] == []


def test_a_kept_series_that_cannot_be_extended_expires():
    old, new, days = frames()
    new.loc[days[-1], 'A'] = 99.0                               # only a later close: no common day
    assert prices.keep_history(new, old)[1][0]['appended'] is False   # 1 later session: kept
    _, fresh, _ = frames()
    longer = fresh.reindex(pd.bdate_range(days[0], periods=400 + prices.MAX_STALE))
    longer.loc[longer.index[-1], 'A'] = 99.0
    out, kept = prices.keep_history(longer, old)
    assert kept == [] and out['A'].dropna().tolist() == [99.0]


def test_unpriced_bars_reports_sessions_most_members_lack_and_fills_nothing():
    # 2026-12-15: Yahoo's daily bar had volume but no prices; the newest close stays 12-14.
    idx = pd.to_datetime(['2026-12-11', '2026-12-14', '2026-12-15'])
    close = pd.DataFrame({'AAPL': [338.65, 332.67, np.nan], 'MSFT': [439.91, 428.19, np.nan],
                          'NVDA': [180.0, 178.0, np.nan], 'SPY': [705.29, 697.43, 690.0]}, index=idx)
    members = ['AAPL', 'MSFT', 'NVDA', 'GONE']                 # GONE: no column; SPY is a benchmark, not counted
    assert prices.unpriced_bars(close, members) == [{'date': '2026-12-15', 'priced': 0, 'members': 3}]
    assert close[['AAPL', 'MSFT', 'NVDA']].iloc[-1].isna().all()        # nothing was filled
    close.loc[pd.Timestamp('2026-12-15'), 'AAPL'] = 335.0              # a partial bar: still reported
    assert prices.unpriced_bars(close, members)[0]['priced'] == 1
    close.loc[pd.Timestamp('2026-12-16')] = [336.0, 430.0, 179.0, 692.0]   # the next day priced: the hole stays listed
    assert [b['date'] for b in prices.unpriced_bars(close, members)] == ['2026-12-15']
    assert prices.unpriced_bars(close.iloc[:2], members) == [] and prices.unpriced_bars(close, ['X']) == []
