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


def test_dropped_rows_flags_figures_the_source_stopped_sending():
    today = date(2026, 12, 8)
    store = {f'S{i}': {'annual': {p: [{'seen': '2026-11-28', 'kind': 'new', 'values': {'revenue': 10.0, 'eps': 1.0, 'shares': 5.0}}]
                                  for p in ('2024-12-31', '2025-12-31')}} for i in range(30)}
    vals = {'revenue': 10.0, 'eps': 1.0, 'shares': 5.0}

    def rec(day='2026-12-07', **v):
        return {'fetched': day + 'T08:00:00+00:00', 'annual': {'2024-12-31': dict(vals), '2025-12-31': {**vals, **v}}}
    fine = {f'S{i}': rec() for i in range(30)}
    assert health.dropped_rows(fine, store, today)[0] == 'ok'
    # eps empty and shares only filled from the store (held): both flagged, with the day
    gone = {f'S{i}': {**rec('2026-12-05', eps=None), 'held': {'annual': {'2025-12-31': {'shares': '2026-11-28'}}}} for i in range(25)}
    status, detail = health.dropped_rows({**fine, **gone}, store, today)
    assert status == 'uyarı' and 'eps %50 (2026-12-05)' in detail and 'shares %50' in detail and 'revenue' not in detail
    # judged per day: the same loss is not diluted by many sound records fetched on another day
    many = {f'T{i}': rec() for i in range(200)}
    assert health.dropped_rows({**many, **gone}, {**store, **{f'T{i}': store['S0'] for i in range(200)}}, today)[0] == 'uyarı'
    # old retrievals are not judged; a handful of gaps stays below the threshold
    stale = {s: {**r, 'fetched': '2026-11-20T08:00:00+00:00'} for s, r in gone.items()}
    both = {**store, **{f'T{i}': store['S0'] for i in range(200)}}
    assert health.dropped_rows({**many, **stale}, both, today)[0] == 'ok'
    assert health.dropped_rows({**fine, 'S1': rec(eps=None), 'S2': rec(eps=None)}, store, today)[0] == 'ok'


def test_dropped_rows_counts_a_vanished_period_and_is_not_ok_without_data():
    today = date(2026, 12, 8)
    store = {f'S{i}': {'quarterly': {p: [{'seen': '2026-11-28', 'kind': 'new', 'values': {'revenue': 10.0}}]
                                     for p in ('2025-12-31', '2026-03-31', '2026-06-30')}} for i in range(30)}
    # the middle quarter is gone from every record (too few rows left), the oldest one is still there
    recs = {f'S{i}': {'fetched': '2026-12-07', 'quarterly': {'2025-12-31': {'revenue': 10.0}, '2026-06-30': {'revenue': 10.0}}}
            for i in range(30)}
    status, detail = health.dropped_rows(recs, store, today)
    assert status == 'uyarı' and 'revenue %33' in detail
    # a period older than everything the record keeps has only aged out: not a loss
    aged = {s: {**r, 'quarterly': {'2026-06-30': {'revenue': 10.0}}} for s, r in recs.items()}
    assert health.dropped_rows(aged, store, today)[0] == 'ok'
    # nothing recent, no store, too few values, or an unreadable date: not verified rather than ok
    assert health.dropped_rows({}, store, today)[0] == health.NOT_VERIFIED
    assert health.dropped_rows(recs, {}, today)[0] == health.NOT_VERIFIED
    few = {f'S{i}': recs[f'S{i}'] for i in range(5)}
    assert health.dropped_rows(few, store, today)[0] == health.NOT_VERIFIED
    assert health.dropped_rows({'X': {'fetched': 'n/a', 'quarterly': {}}}, store, today)[0] == health.NOT_VERIFIED


def test_step_freshness_flags_skipped_and_stale_outputs():
    # continue-on-error steps leave their old file in place; size checks alone missed that (2026-12-13).
    from datetime import datetime, timezone
    now = datetime(2026, 12, 14, 23, 0, tzinfo=timezone.utc)
    run = health.stamp({'generatedAt': '2026-12-14T22:30+00:00'})
    fresh = {'generatedAt': '2026-12-15T01:35+03:00'}                       # 22:35 UTC, written after prices.json
    status, detail = health.step_freshness({'risk.json': fresh, 'pairs.json': fresh}, run, now)
    assert status == 'ok' and '2 adım çıktısı' in detail
    status, detail = health.step_freshness({'risk.json': fresh, 'options.json': {'generatedAt': '2026-12-12T15:00+03:00'}}, run, now)
    assert status == 'uyarı' and 'options.json (2026-12-12 12:00 UTC)' in detail and 'risk.json' not in detail
    status, detail = health.step_freshness({'backtest.json': {'generatedAt': '2026-12-08T15:00+03:00'},
                                            'sector-macro.json': None, 'pairs.json': {}}, run, now)
    assert status == 'hata'
    assert 'backtest.json (6.5 gün)' in detail and 'sector-macro.json (yok)' in detail and 'pairs.json (tarih yok)' in detail


def test_step_freshness_weekly_file_has_its_own_limit():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 14, 23, 0, tzinfo=timezone.utc)
    saturday = {'generatedAt': '2026-12-12T15:00+03:00'}
    assert health.step_freshness({}, None, now, weekly=('nasdaq-universe.json', saturday))[0] == 'ok'
    old = {'generatedAt': '2026-12-03T15:00+03:00'}
    status, detail = health.step_freshness({}, None, now, weekly=('nasdaq-universe.json', old))
    assert status == 'hata' and 'cumartesi görevi' in detail


def test_step_freshness_age_only_and_bad_dates():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 14, 23, 0, tzinfo=timezone.utc)
    run = health.stamp({'generatedAt': '2026-12-14T22:30+00:00'})
    before_prices = {'generatedAt': '2026-12-14T22:29+00:00'}     # universe.py runs before prices.py
    assert health.step_freshness({'universe.json': before_prices}, run, now)[0] == 'ok'
    assert health.stamp({'generatedAt': 'not a date'}) is None and health.stamp(None) is None
    status, detail = health.step_freshness({'risk.json': {'generatedAt': '14.12.2026'}}, run, now)
    assert status == 'hata' and 'risk.json (tarih yok)' in detail


def test_ratios_left_on_an_old_year_are_counted():
    fine = {f'S{i}': {'basis': 'TTM 2026-09-30', 'balance': '2026-09-30'} for i in range(60)}
    fine['N'] = {'basis': 'FY 2026-06-30', 'balance': '2026-09-30'}                       # one quarter on: a new year just closed
    ok, detail = health.old_year({**fine, 'BA': {'basis': 'FY 2025-12-31', 'balance': '2026-09-30'}})
    assert ok and '1 şirkette' in detail and detail.endswith('BA')
    assert not health.old_year({'BA': {'basis': 'FY 2025-12-31', 'balance': '2026-09-30'}, 'X': {}})[0]
