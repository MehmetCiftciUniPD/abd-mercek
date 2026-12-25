"""oneoff: large one-off items beside the P/E (offline, figures of 2026-12)."""
import oneoff as o

BAL = {'assets': 100.0, 'liabilities': 60.0, 'equity': 39.0}
QS = ['2026-09-30', '2026-06-30', '2026-03-31', '2025-12-31']


def rec(normal, equity=(None,) * 4):
    return {'quarterly': {q: {} for q in QS + ['2025-09-30']}, 'oneoff': {'quarterly': {q: [n, e] for q, n, e in zip(QS, normal, equity)}}}


def test_periods_keep_four_quarters_and_one_year():
    raw = {'annual': {'2025-12-31': {o.NORMAL: 5e6}, '2024-12-31': {o.NORMAL: 4e6}},
           'quarterly': {**{q: {o.NORMAL: 1.04e6, o.EQUITY: 2e6} for q in QS}, '2025-09-30': {o.NORMAL: 9e6}}}
    got = o.periods(raw)
    assert got['annual'] == {'2025-12-31': [5.0, None]} and got['quarterly'] == {q: [1.0, 2.0] for q in QS}
    assert o.periods({'annual': {'2025-12-31': {'Net Income': 1.0}}}) == {}


def test_normalized_income():
    assert o.signs(rec([30000.0, 33000.0, 34000.0, 34229.9]), 235310.0, BAL) == {'normal': 131229.9}     # GOOGL
    assert o.signs(rec([24.0, 24.0, 24.0, 20.0]), 100.0, BAL) == {}                                         # 8% apart
    assert o.signs(rec([1.0, None, 1.0, 1.0]), 100.0, BAL) == {}                                            # a quarter unknown
    assert o.signs(rec([1.0] * 4), None, BAL) == {} and o.signs({'quarterly': {}}, 5.0, BAL) == {}
    assert o.signs(rec([1.0] * 4), 100.0, {**BAL, 'equity': 20.0}) == {}                                    # outside owners


def test_a_normalized_loss_needs_a_weak_operating_profit():
    loss = rec([-46.0] * 4)
    assert o.signs(loss, 4414.7, BAL, flows={'operating': 4200.0, 'interest': 170.0}) == {}                 # CME
    assert o.signs(loss, 1889.0, BAL, flows={'operating': -5000.0}) == {'normal': -184.0}                   # BA


def test_one_quarters_equity_gain():
    fis = rec([356.0, 231.0, 2428.0, 521.0], (0.0, None, 2214.0, 166.0))
    assert o.signs(fis, 3463.0, BAL) == {'equity': ['2026-03-31', 2214.0]}
    even = rec([860.0, 773.0, 990.0, 798.0], (668.0, 547.0, 367.0, 414.0))                                  # SRE: every quarter
    assert o.signs(even, 3062.0, BAL) == {}


def test_preferred_dividends_are_not_a_one_off():
    raw = {'quarterly': {'2026-09-30': {o.NORMAL: 80e6, o.TOTAL: 75e6, o.COMMON: 38e6}}}                       # EQPT
    assert o.periods(raw) == {'quarterly': {'2026-09-30': [43.0, None]}}
