"""Health statuses: a check that did not run is never 'ok' (confirmed defect, fixed 2026-11-29)."""
from datetime import date

import health


def test_comparison_not_run_is_not_verified():
    status, detail = health.secondary_status(0, [])
    assert status == health.NOT_VERIFIED and status != 'ok'


def test_comparison_run_without_differences_is_ok():
    assert health.secondary_status(100, [])[0] == 'ok'


def test_comparison_with_many_differences_warns():
    assert health.secondary_status(100, ['x'] * 5)[0] == 'uyarı'


def quarters(*ends):
    return {'quarterly': {e: {} for e in ends}}


def test_period_freshness_uses_reporting_period_not_collection_time():
    today = date(2026, 11, 29)
    companies = {'A': quarters('2026-09-30'), 'B': quarters('2026-06-30'), 'C': quarters('2025-12-31')}
    ok, detail = health.period_freshness(companies, ['A', 'B', 'C'], today)
    assert '1 şirkette 180 günden eski: C' in detail
    assert ok   # one stale company of three is within the tolerance of five


def test_period_freshness_counts_missing_quarterly_tables():
    ok, detail = health.period_freshness({}, [f'S{i}' for i in range(10)], date(2026, 11, 29))
    assert not ok and '10 şirkette çeyreklik tablo yok' in detail


def test_pairs_benjamini_hochberg_matches_known_example():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location('pairs', pathlib.Path(__file__).resolve().parents[1] / 'research' / 'pairs.py')
    pairs = importlib.util.module_from_spec(spec); spec.loader.exec_module(pairs)
    q = pairs.bh([0.01, 0.04, 0.03, 0.005])
    assert [round(x, 4) for x in q] == [0.02, 0.04, 0.04, 0.02]


def test_pairs_rolling_z_uses_only_past_prices():
    import importlib.util, pathlib
    import numpy as np, pandas as pd
    spec = importlib.util.spec_from_file_location('pairs', pathlib.Path(__file__).resolve().parents[1] / 'research' / 'pairs.py')
    pairs = importlib.util.module_from_spec(spec); spec.loader.exec_module(pairs)
    idx = pd.bdate_range('2024-01-01', periods=400)
    rng = np.random.default_rng(0)
    b = np.cumsum(rng.normal(0, 0.01, 400)); a = b + rng.normal(0, 0.005, 400)
    full = dict(pairs.rolling_z(a, b, idx))
    a2 = a.copy(); a2[-1] += 5                      # a shock on the last day
    changed = dict(pairs.rolling_z(a2, b, idx))
    last = max(full)
    assert all(full[d] == changed[d] for d in full if d != last)   # earlier z-scores ignore later prices


def test_price_history_names_lost_members_and_kept_series():
    ok, detail = health.price_history({'gaps': [{'symbol': 'AES', 'reason': 'yetersiz geçmiş'}],
                                       'historyKept': [{'ticker': 'TECH', 'last': '2026-12-02'}]})
    assert not ok and 'AES' in detail and "TECH (2026-12-02'e kadar)" in detail
    assert health.price_history({'gaps': [], 'historyKept': []}) == (True, 'her üyenin fiyat geçmişi tam')
    assert health.price_history({})[0]                       # an older prices.json without the fields
    many = health.price_history({'gaps': [{'symbol': f'S{i}'} for i in range(12)]})[1]
    assert many.endswith('S9 +2')
