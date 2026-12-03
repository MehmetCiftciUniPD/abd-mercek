"""Weekly resampling never labels a week with a date that has not happened yet."""
import pandas as pd

from common import weekly


def test_unfinished_week_keeps_its_last_close_date():
    days = pd.bdate_range('2026-11-16', '2026-12-02')           # Mon 16 Nov .. Wed 2 Dec
    s = pd.Series(range(len(days)), index=days, dtype=float)
    w, unfinished = weekly(s, today='2026-12-02')
    assert unfinished
    assert [d.date().isoformat() for d in w.index] == ['2026-11-20', '2026-11-27', '2026-12-02']
    assert w.iloc[-1] == s.iloc[-1]


def test_finished_weeks_keep_the_friday_label():
    days = pd.bdate_range('2026-11-16', '2026-11-27')
    s = pd.Series(1.0, index=days)
    w, unfinished = weekly(s, today='2026-11-28')
    assert not unfinished and w.index[-1].date().isoformat() == '2026-11-27'


def test_a_lagging_series_ending_mid_week_is_not_a_full_week():
    # A FRED series whose last value is Tuesday 24 Nov, read on 3 Dec: not a Friday-to-Friday change.
    days = pd.bdate_range('2026-11-16', '2026-11-24')
    w, unfinished = weekly(pd.Series(1.0, index=days), today='2026-12-03')
    assert unfinished and w.index[-1].date().isoformat() == '2026-11-24'
    # A Friday holiday as the newest week is treated the same way (conservative) until the next week arrives.
    hol = pd.bdate_range('2026-11-16', '2026-11-26')
    assert weekly(pd.Series(1.0, index=hol), today='2026-11-30')[1]


def test_frames_work_and_empty_input_is_returned_as_is():
    days = pd.bdate_range('2026-11-23', '2026-12-01')
    df = pd.DataFrame({'A': 1.0, 'B': 2.0}, index=days)
    w, unfinished = weekly(df, today='2026-12-01')
    assert unfinished and list(w.columns) == ['A', 'B'] and w.index[-1].date().isoformat() == '2026-12-01'
    e, u = weekly(pd.Series(dtype=float), today='2026-12-01')
    assert e.empty and not u
