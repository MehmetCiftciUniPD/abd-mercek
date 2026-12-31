"""smc-study.py measures the events the site itself reads (smc.structure), never with a later bar."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

import smc

spec = importlib.util.spec_from_file_location('smc_study', Path(__file__).resolve().parents[1] / 'research' / 'smc-study.py')
study = importlib.util.module_from_spec(spec)
spec.loader.exec_module(study)

WAVE = [float(x) for x in [*range(10, 21), *range(19, 9, -1), *range(11, 26), *range(24, 4, -1)]] + [5.0] * 10


def frames(closes, lows=None):
    days = pd.bdate_range('2026-01-02', periods=len(closes))
    close = pd.DataFrame({'A': closes}, days)
    low = close - .1
    for t, x in (lows or {}).items():
        low.iloc[t, 0] = x
    return close, close + .1, low


def test_events_are_the_sites_own_and_dated_by_the_break():
    close, high, low = frames(WAVE)
    out = study.found(close, high, low)
    events = smc.structure(list(close.index), high['A'].tolist(), low['A'].tolist(), close['A'].tolist())[0]
    broke = [d for name, t in out.items() if 'süpürme' not in name for d in t.index[t['A']]]
    assert events and sorted(e['d'] for e in events) == sorted(broke)
    up = close.index.get_loc(out['yukarı BOS'].index[out['yukarı BOS']['A']][0])
    assert close['A'].iloc[up] > 20.1 >= close['A'].iloc[up - 1]      # the first close beyond the swing high, not the swing itself


def test_no_event_needs_a_later_bar():
    close, high, low = frames(WAVE)
    read = lambda n: smc.structure(list(range(n)), *(f['A'].tolist()[:n] for f in (high, low, close)))[0]
    whole = read(len(close))
    for n in range(25, len(close)):
        assert read(n) == [e for e in whole if e['d'] < n]


def test_every_sweep_counts_and_a_day_without_a_whole_bar_is_no_event():
    closes = [float(x) for x in [*range(20, 9, -1), *range(11, 24)]] + [15.0] * 40
    close, high, low = frames(closes, {25: 9.0, 27: 9.0})             # twice below the low of 9.9, closing back above it
    sweep = study.found(close, high, low)['dip süpürmesi']['A']
    assert list(np.flatnonzero(sweep)) == [25, 27]
    low.iloc[25, 0] = np.nan
    assert list(np.flatnonzero(study.found(close, high, low)['dip süpürmesi']['A'])) == [27]
    high.iloc[27, 0] = 14.0                                            # below the close of 15: the site drops this bar
    assert not study.found(close, high, low)['dip süpürmesi']['A'].any()


def test_every_year_of_the_prices_is_read():
    """The site reads the last year only; the study reads all it downloaded."""
    close, high, low = frames(WAVE + [5.0 + .001 * i for i in range(600)])
    first = study.found(close, high, low)['yukarı BOS'].index[study.found(close, high, low)['yukarı BOS']['A']][0]
    assert close.index[-1] - first > pd.Timedelta(days=700)


def test_the_result_starts_after_the_next_close(monkeypatch):
    """Bought at the next session's close: the move of the event's own day and of the day after is not in it."""
    monkeypatch.setattr(study, 'WARM_UP', 0)
    monkeypatch.setattr(study, 'found', lambda close, high, low: {'x': pd.DataFrame({'A': [False] * 3 + [True] + [False] * 8, 'B': False}, close.index)})
    total = pd.DataFrame({'A': [100.] * 3 + [150., 200., 220.] + [220.] * 6, 'B': 100.}, pd.bdate_range('2026-01-02', periods=12))
    one = next(r for r in study.study(total, total, total, total) if r[:2] == ('x', 1))
    assert one[2] == 1 and abs(one[3] - .05) < 1e-9                   # +10% against a mean of +5%
