"""share_basis.aligned: balance-sheet share counts Yahoo leaves on the old basis after a split (offline)."""
import share_basis as b


def rec(now, splits, quarterly=None, annual=None):
    make = lambda x: {p: {'sharesOut': n, 'shares': s} for p, (n, s) in (x or {}).items()}
    return {'info': {'sharesOutstanding': now * 1e6}, 'splits': splits, 'quarterly': make(quarterly), 'annual': make(annual)}


def test_split_after_the_last_statement():
    r = rec(1138.3, [['2026-11-20', 8.0]], {'2026-09-30': (144.0, 1232.0)}, {'2026-06-30': (146.0, 1264.0), '2025-06-30': (146.0, None)})   # SNDK
    assert b.aligned(r) == {'quarterly': {'2026-09-30': 1152.0}, 'annual': {'2026-06-30': 1168.0, '2025-06-30': 1168.0}}
    assert r['annual']['2026-06-30']['sharesOut'] == 146.0                  # Yahoo's figure is kept
    assert b.with_aligned(r, 'annual', '2026-06-30')['sharesOut'] == 1168.0


def test_restated_periods_stay_and_only_the_missing_splits_are_applied():
    splits = [['2026-03-23', 1.5], ['2026-07-20', 1.5]]                     # SNEX: the June quarter is restated, March for the first only
    r = rec(121.6, splits, {'2026-06-30': (120.0, 186.7), '2026-03-31': (79.0, 122.2), '2025-12-31': (78.5, 120.7)})
    assert b.aligned(r) == {'quarterly': {'2026-03-31': 118.5, '2025-12-31': 117.75}}


def test_spin_off_classes_and_unknown_basis():
    assert b.aligned(rec(400.0, [['2021-11-02', 1.973]], {'2021-07-31': (760.0, 780.0), '2026-07-31': (680.0, 700.0)})) == {}   # DELL
    # One listed class (100) of two; the diluted average has both and says the count is on the old basis.
    assert b.aligned(rec(100.0, [['2026-11-20', 4.0]], {'2026-09-30': (50.0, 205.0)})) == {'quarterly': {'2026-09-30': 200.0}}
    assert b.aligned(rec(900.0, [['2026-11-20', 4.0]], {'2026-09-30': (50.0, None)})) == {'quarterly': {'2026-09-30': None}}
    assert b.aligned(rec(900.0, [], {'2026-09-30': (50.0, None)})) == {}


def test_a_real_issue_is_not_read_as_a_split():
    # 3:2 split, both periods restated, 100 -> 130 million sold: 150 would be nearer to 130 than 100 is.
    r = rec(130.0, [['2026-05-01', 1.5]], {'2026-06-30': (130.0, 128.0), '2026-03-31': (100.0, 100.0)})
    assert b.aligned(r) == {}
    # CLBK: count and average both on the old basis, 2.6 times below the newer count.
    r = rec(269.5, [['2026-07-21', 2.2]], {'2026-09-30': (269.55, 251.7), '2026-06-30': (104.06, 101.95)})
    assert b.aligned(r) == {'quarterly': {'2026-06-30': 228.93}}


def test_eps_divided_by_a_split_twice():
    # ASST: the year-end count comes from the annual statement, the average from the quarter.
    r = rec(120.8, [['2024-07-02', 0.2], ['2026-02-06', 0.05]],
            {'2025-06-30': (31.77, 31.77), '2025-12-31': (None, 2.2), '2026-09-30': (98.01, 4.53)}, {'2025-12-31': (44.71, None)})
    assert b.eps_twice(r) == {'quarterly': ['2025-12-31', '2026-09-30']}
    r['info']['sharesOutstanding'] = 180e6                                  # more shares sold since: still marked
    assert b.eps_twice(r) == {'quarterly': ['2025-12-31', '2026-09-30']}
    # Two share classes with a 2:1 split; one quarter with a large issue at its end.
    assert b.eps_twice(rec(100.0, [['2024-06-10', 2.0]], {'2026-06-30': (100.0, 205.0), '2026-09-30': (100.0, 205.0)})) == {}
    assert b.eps_twice(rec(100.0, [['2024-06-10', 0.1]], {'2026-06-30': (10.0, 10.0), '2026-09-30': (100.0, 10.0)})) == {}
    # VEON: 25 ordinary shares per ADR and an old 1:25 split; Yahoo's current count is the ADR one.
    assert b.eps_twice(rec(68.9, [['2023-03-08', 0.04]], {'2026-09-30': (1699.8, 70.25)})) == {}
    assert b.eps_twice(rec(1138.3, [['2026-11-20', 8.0]], {'2026-09-30': (144.0, 1232.0)})) == {}      # SNDK
    assert b.eps_twice(rec(100.0, [], {'2026-09-30': (100.0, 5.0)})) == {}


def test_a_throttled_split_lookup_keeps_the_stored_splits():
    import fundamentals as f
    old = {'splits': [['2024-06-10', 10.0]]}
    assert f.keep_splits({'splits': []}, old)['splits'] == [['2024-06-10', 10.0]]
    assert f.keep_splits({}, old)['splits'] == [['2024-06-10', 10.0]]
    assert f.keep_splits({'splits': [['2026-11-20', 8.0]]}, old)['splits'] == [['2024-06-10', 10.0], ['2026-11-20', 8.0]]
    assert 'splits' not in f.keep_splits({}, None)


def test_two_classes_are_compared_with_all_shares_together():
    # SENEA, 5:1: 24.7 million A shares now, 33.9 million of both classes; the diluted average is not restated either.
    r = rec(24.7, [['2026-11-17', 5.0]], {'2026-09-30': (6.77, 6.84)})
    r['info'].update(marketCap=1184e6, currentPrice=34.97)
    assert b.aligned(r) == {'quarterly': {'2026-09-30': 33.85}}
    assert b.count_at(r, '2026-09-30') == 33.85 and b.count_at(r, '2026-06-30') is None
