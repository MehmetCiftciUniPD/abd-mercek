"""A run during the US session must not store that day's bar as a close (2026-12-02: a run at 12:34 ET)."""
from datetime import datetime, timezone

import pandas as pd

from common import drop_unfinished

DAYS = pd.bdate_range('2026-11-30', '2026-12-02')                    # Mon .. Wed
FRAME = pd.DataFrame({'AAPL': [1.0, 2.0, 3.0], 'SPY': [4.0, 5.0, 6.0]}, index=DAYS)


def at(utc):
    return datetime.fromisoformat(utc).replace(tzinfo=timezone.utc)


def test_bar_of_a_session_in_progress_is_dropped():
    out = drop_unfinished(FRAME, at('2026-12-02 17:34'))              # 12:34 New York
    assert list(out.index) == list(DAYS[:2])


def test_finished_session_and_next_morning_keep_the_bar():
    assert len(drop_unfinished(FRAME, at('2026-12-02 22:17'))) == 3   # 17:17 New York, after the close
    assert len(drop_unfinished(FRAME, at('2026-12-03 15:00'))) == 3   # next day in session: Wed is final


def test_weekend_holiday_and_empty_frames_are_unchanged():
    assert len(drop_unfinished(FRAME, at('2026-12-05 15:54'))) == 3   # Saturday
    holiday = FRAME.iloc[:2]                                          # no row for today
    assert len(drop_unfinished(holiday, at('2026-12-02 17:34'))) == 2
    assert drop_unfinished(FRAME.iloc[:0], at('2026-12-02 17:34')).empty


def test_new_york_daylight_time_is_used():
    # 13 Jul 2026, 20:15 UTC = 16:15 EDT: still before SESSION_DONE (16:30), so the bar is not yet final.
    days = pd.bdate_range('2026-07-09', '2026-07-13')
    frame = pd.Series([1.0, 2.0, 3.0], index=days)
    assert len(drop_unfinished(frame, at('2026-07-13 20:15'))) == 2
    assert len(drop_unfinished(frame, at('2026-07-13 20:45'))) == 3


def test_new_york_index_and_multiindex_columns():
    days = pd.bdate_range('2026-11-30', '2026-12-02', tz='America/New_York')
    cols = pd.MultiIndex.from_product([['Close', 'Volume'], ['AAPL', 'SPY']])
    frame = pd.DataFrame([[1.0] * 4] * 3, index=days, columns=cols)
    out = drop_unfinished(frame, at('2026-12-02 17:34'))
    assert len(out) == 2 and list(out['Close'].columns) == ['AAPL', 'SPY']
