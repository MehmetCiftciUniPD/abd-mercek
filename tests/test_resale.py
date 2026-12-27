"""Fleet companies: used cars sold are part of free cash flow (CAR)."""
import resale

M = 1e6
CAR = [(2303, 2007), (4349, 2368), (3523, 3785), (3552, 3200)]


def raw(pairs):
    ends = ('2026-09-30', '2026-06-30', '2026-03-31', '2025-12-31')
    return {'quarterly': {p: {resale.OPERATING: 600 * M, resale.SPENT: -a * M, **({resale.SOLD: b * M} if b else {})}
                          for p, (a, b) in zip(ends, pairs)}}


def test_a_fleet_is_sold_every_quarter():
    assert resale.recurring(raw(CAR)) == {'end': '2026-09-30', 'sold': 11360.0}


def test_one_large_sale_is_not_a_fleet():
    assert resale.recurring(raw([(20, 502), (20, 0), (18, 0), (17, 0)])) is None
    assert resale.recurring(raw(CAR[:3])) is None and resale.recurring({}) is None
