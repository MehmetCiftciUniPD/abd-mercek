"""parent_equity.py: the parent's equity where Yahoo's row is 0."""
import parent_equity as pe

E, C, T, M, A = pe.EQUITY, pe.COMMON, pe.TOTAL, pe.MINORITY, pe.ASSETS
PAGP = {E: 0.0, C: 1475e6, T: 13681e6, M: 12206e6, A: 30498e6}


def test_zero_is_replaced_by_total_less_minority():
    raw = {'annual': {}, 'quarterly': {'2026-09-30': PAGP}}
    out, fixed = pe.repair(raw)
    assert out['quarterly']['2026-09-30'][E] == 1475e6 and fixed == {'quarterly': ['2026-09-30']}
    assert raw['quarterly']['2026-09-30'][E] == 0.0                                       # the input stays


def test_common_row_follows_only_without_preferred_shares():
    xe = {E: 0.3e6, C: 0.3e6, T: 2038e6, M: 553e6, A: 2220e6}
    row = lambda rows: pe.repair({'quarterly': {'p': rows}})[0]['quarterly']['p']
    assert row(xe)[C] == row(xe)[E] == 1485e6
    assert row({**xe, pe.PREFERRED: 100e6})[C] == 0.3e6


def test_real_figures_and_unknowns_stay():
    assert pe.missing({E: 14272e6, T: 14272e6, M: 80e6, A: 78715e6}) is None              # LLY 2024: two real figures
    assert pe.missing({E: 0.0, T: 12206e6, M: 12206e6, A: 30498e6}) is None               # really nothing for the parent
    for k in (E, T, M, A):
        assert pe.missing({**PAGP, k: None}) is None
