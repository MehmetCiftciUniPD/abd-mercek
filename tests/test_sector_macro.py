"""Sector macro sensitivities recover known coefficients and never fill missing weeks."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

spec = importlib.util.spec_from_file_location('sector_macro', Path(__file__).resolve().parents[1] / 'research' / 'sector-macro.py')
sm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sm)


def synthetic(weeks=300, seed=1):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range('2020-01-06', periods=weeks * 5)
    fri = days[days.dayofweek == 4]
    n = len(fri)
    mkt, y10, vix = rng.normal(0, .02, n), rng.normal(0, .1, n), rng.normal(0, 1.5, n)
    oil, usd = rng.normal(0, .04, n), rng.normal(0, .008, n)
    true = {'mkt': 1.2, 'y10': -0.05, 'vix': 0.0, 'oil': 0.3, 'usd': -0.8}
    sec = sum(true[k] * x for k, x in zip(true, (mkt, y10, vix, oil, usd))) + rng.normal(0, .005, n)
    px = pd.DataFrame({'SPY': 100 * np.cumprod(1 + mkt), 'XLE': 50 * np.cumprod(1 + sec)}, index=fri)
    daily = px.reindex(days).ffill().bfill()
    lv = lambda v: {'h': {'d': [d.date().isoformat() for d in fri], 'v': list(v)}}
    macro = {'DGS10': lv(3 + np.cumsum(y10)), 'VIXCLS': lv(20 + np.cumsum(vix)), 'DCOILWTICO': lv(70 * np.cumprod(1 + oil)),
             'DTWEXBGS': lv(100 * np.cumprod(1 + usd))}
    return daily, macro, true


def test_recovers_known_sensitivities(monkeypatch):
    monkeypatch.setattr(sm, 'SECTORS', {'XLE': 'Enerji'})
    daily, macro, true = synthetic()
    df = sm.design(daily, macro)
    f = sm.fit(df, 'XLE')
    for k, b in true.items():
        assert abs(f['b'][k] - b) < 0.05 * max(1, abs(b)) + 0.02, (k, f['b'][k], b)
    assert f['n'] >= 250 and f['r2'] > 0.9


def test_a_missing_macro_week_drops_the_week_not_fills_it(monkeypatch):
    monkeypatch.setattr(sm, 'SECTORS', {'XLE': 'Enerji'})
    daily, macro, _ = synthetic()
    full = sm.fit(sm.design(daily, macro), 'XLE')['n']
    macro['DGS10']['h']['v'][150] = None
    assert sm.fit(sm.design(daily, macro), 'XLE')['n'] == full - 2     # both changes touching that week are gone


def test_bh_matches_hand_computation():
    q = sm.bh([0.01, 0.04, 0.03, 0.2])
    assert [round(x, 4) for x in q] == [0.04, 0.0533, 0.0533, 0.2]
