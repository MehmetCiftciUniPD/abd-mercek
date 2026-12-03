import numpy as np
import pandas as pd

import execution


def _px():
    days = pd.bdate_range('2024-01-01', '2024-04-30')
    return pd.DataFrame({'A': np.arange(len(days), dtype=float) + 100, 'B': 50.0}, index=days)


def test_next_session_is_the_first_session_after_the_month_end():
    px = _px()
    labels = px.resample('ME').last().index
    e = execution.next_session(px, labels)
    # January's last session is 31 Jan; the trade is at the close of 1 Feb
    assert e.loc['2024-01-31', 'A'] == px.loc['2024-02-01', 'A']
    # the last month has no later session: unknown, never the month-end close itself
    assert np.isnan(e.loc['2024-04-30', 'A'])


def test_next_session_does_not_see_a_jump_two_sessions_later_and_keeps_gaps():
    px = _px()
    px.loc['2024-02-02', 'A'] = 1e6            # a jump the day after the entry session
    px.loc['2024-03-01', 'B'] = np.nan         # no price on the entry session: the next close it trades at
    px.loc['2024-03-04', 'B'] = 51.0
    px.loc['2024-04-01':'2024-04-08', 'A'] = np.nan   # no price for six sessions: unknown, never an earlier close
    labels = px.resample('ME').last().index
    e = execution.next_session(px, labels)
    assert e.loc['2024-01-31', 'A'] == px.loc['2024-02-01', 'A']
    assert e.loc['2024-02-29', 'B'] == 51.0
    assert np.isnan(e.loc['2024-03-31', 'A'])


def test_adv_uses_only_volume_up_to_the_decision_date():
    days = pd.bdate_range('2024-01-01', '2024-06-28')
    dv = pd.DataFrame({'A': 1e6}, index=days)
    base = execution.adv(dv, dv.resample('ME').last().index)
    dv.loc['2024-04-01':, 'A'] = 1e12           # later liquidity must not reach earlier months
    later = execution.adv(dv, dv.resample('ME').last().index)
    assert base.loc['2024-03-31', 'A'] == later.loc['2024-03-31', 'A'] == 1e6
    assert later.loc['2024-06-30', 'A'] > 1e6
    # fewer than ADV_MIN_DAYS sessions: unknown
    assert np.isnan(base.loc['2024-01-31', 'A'])


def test_capacity_and_costs():
    assert execution.capacity([1e8, 5e7, 2e8]) == 3 * 5e7 * execution.PARTICIPATION
    assert execution.capacity([1e8, None]) is None
    assert execution.capacity([1e8, float('nan')]) is None
    assert execution.capacity([]) is None
    assert execution.cost(0.5, 'base') == 0.5 * execution.SCENARIOS['base']
    assert execution.SCENARIOS['low'] < execution.SCENARIOS['base'] < execution.SCENARIOS['high']
