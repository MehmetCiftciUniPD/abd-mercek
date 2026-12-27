"""balance_rows: rows of a half-read balance sheet (offline, Yahoo's figures of 2026-12, millions)."""
import balance_rows as b


def sheet(debt, leases, other, equity, total, owed, assets, **more):
    return {b.DEBT: debt, b.LEASES: leases, b.OTHER: other, b.EQUITY: equity, b.TOTAL: total, b.LIABILITIES: owed, b.ASSETS: assets, **more}


def quarters(*rows):
    return b.repair({'annual': {}, 'quarterly': dict(zip(('2026-03-31', '2026-06-30', '2026-09-30'), rows))})


IART_JUNE = sheet(2048.9, 176.6, 194.4, 1043.4, 1043.4, 2520.1, 3563.5, **{b.LONG: 1828.7, b.CURRENT: 43.6})
IART_SEPT = sheet(175.7, 175.7, 2112.2, 2468.4, 1066.6, 2441.2, 3507.8, **{b.COMMON: 2468.4})


def test_borrowings_swept_into_other_liabilities_leave_the_debt_blank():
    out, fixed = quarters(IART_JUNE, IART_SEPT)
    got = out['quarterly']['2026-06-30']
    assert fixed == {'quarterly': {'2026-06-30': ['equity', 'debt']}}
    assert got[b.DEBT] is None and got[b.LONG] is None and got[b.EQUITY] == got[b.COMMON] == 1066.6
    assert IART_SEPT[b.DEBT] == 175.7 and IART_SEPT[b.EQUITY] == 2468.4              # the input stays


def test_two_partial_quarters_are_both_compared_with_the_last_whole_one():
    assert set(quarters(IART_JUNE, IART_SEPT, IART_SEPT)[1]['quarterly']) == {'2026-06-30', '2026-09-30'}
    assert quarters(IART_JUNE, IART_SEPT, IART_JUNE)[0]['quarterly']['2026-09-30'][b.DEBT] == 2048.9


def test_a_real_repayment_stays():
    before = sheet(789.0, 186.0, 72.0, 10213.0, 10213.0, 2785.0, 12998.0, **{b.LONG: 583.0, b.CURRENT: 20.0})       # SNDK
    after = sheet(182.0, 182.0, 80.0, 13777.0, 13777.0, 3298.0, 17075.0)
    assert quarters(before, after)[1] == {}
    assert quarters(after, {**after, b.OTHER: 900.0})[1] == {}                                                       # leases only from the start


def test_liabilities_that_repeat_the_assets():
    roiv = sheet(106.6, 106.6, None, 4020.3, None, 4975.8, 4975.8, **{b.MINORITY: 575.4})
    out, fixed = quarters(roiv)
    assert round(out['quarterly']['2026-03-31'][b.LIABILITIES], 1) == 380.1 and fixed['quarterly']['2026-03-31'] == ['liabilities']
    assert b.true_liabilities(sheet(1, 1, None, 0.0, 0.0, 500.0, 500.0)) is None                                     # no equity at all


def test_equity_stays_where_it_can_be_right():
    assert b.true_equity(sheet(1, 1, 1, -275.5, -1031.3, 14139.4, 13108.1, **{b.MINORITY: -755.8}), IART_JUNE) is None          # WYNN: outside owners' deficit
    assert b.true_equity(IART_JUNE, IART_JUNE) is None and b.true_equity(IART_SEPT, IART_JUNE) == 1066.6
    assert b.true_equity({**IART_SEPT, b.TOTAL: None}, IART_JUNE) is None
    assert b.true_equity(IART_SEPT, None) is None and b.true_equity(IART_SEPT, {**IART_JUNE, b.TOTAL: 1500.0}) is None   # outside owners before


def test_a_year_is_not_compared_with_the_year_before():
    old = sheet(870.0, 820.0, 60.0, 1012.0, 1012.0, 1510.0, 2525.0, **{b.LONG: 50.0})                                 # TXRH repaid a small loan
    new = sheet(771.0, 771.0, 115.0, 1142.0, 1142.0, 1636.0, 2793.0)
    assert b.repair({'annual': {'2022-12-31': old, '2023-12-31': new}, 'quarterly': {}})[1] == {}
    year = b.repair({'annual': {'2025-09-30': IART_JUNE, '2026-09-30': IART_SEPT}, 'quarterly': {'2026-06-30': IART_JUNE, '2026-09-30': IART_SEPT}})
    assert year[1]['annual'] == year[1]['quarterly'] == {'2026-09-30': ['equity', 'debt']}
