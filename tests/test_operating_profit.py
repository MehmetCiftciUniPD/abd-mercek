"""scorecard.operating_profit: multiples on the profit of the business itself (offline, figures of 2026-12)."""
from scorecard import older_basis, operating_profit


def test_write_downs_and_gains_stay_out():
    assert operating_profit({'operating': 2774.5, 'depreciation': 556.3, 'ebit': -110.8, 'ebitda': 445.5}) == (2774.5, 3330.8)     # GIS
    assert operating_profit({'operating': -5.0, 'depreciation': 2.0, 'ebit': 9.0, 'ebitda': 11.0}) == (-5.0, -3.0)
    assert operating_profit({'operating': 0, 'depreciation': 2.0, 'ebit': 9.0, 'ebitda': 11.0}) == (0, 2.0)


def test_missing_rows():
    assert operating_profit({'operating': None, 'depreciation': 2.0, 'ebit': 9.0, 'ebitda': 11.0}) == (9.0, 11.0)
    assert operating_profit({'operating': 5.0, 'ebit': 9.0, 'ebitda': 11.0}) == (5.0, 11.0)
    assert operating_profit({}) == (None, None)


def test_texts_have_a_date_per_correction():
    assert older_basis({'opEbitda': 1.0}, '2026-12-25T09:00:00+00:00') and not older_basis({'preferredShare': 0.2}, '2026-12-25T09:00:00+00:00')


def test_charges_of_every_quarter_are_costs():
    import oneoff as o
    q = ['2026-09-30', '2026-06-30', '2026-03-31', '2025-12-31']
    raw = lambda gaps: {'quarterly': {p: {o.OPERATING: 30e6, o.REPORTED: 30e6 - g * 1e6} for p, g in zip(q, gaps)}}
    assert o.recurring(raw([24.2, 22.8, 22.6, 24.2])) == {'end': '2026-09-30', 'cost': 93.8}                    # TRUP
    assert o.recurring(raw([0.0, 0.0, 90.6, 2.0])) is None and o.recurring(raw([1.0, 1.1, 1.0, 1.2])) is None  # one quarter; small
    assert o.recurring({'quarterly': {p: {o.OPERATING: 1.0} for p in q}}) is None
    assert operating_profit({'operating': 121.7, 'depreciation': 10.0}, 93.8) == (27.9, 37.9)


def test_a_partly_given_payout_row_is_unknown():
    from scorecard import returned
    year = {'dividends': -290.4, 'buybacks': None}
    assert returned(year, [{'buybacks': -337.1}, {'buybacks': None}]) is None       # CHD: read as 1.1% instead of 2.4%
    assert returned(year, [{'buybacks': None}, {}]) == 290.4                        # never a buyback
    assert returned({'dividends': -10.0, 'buybacks': -5.0}, []) == 15.0
    assert returned({}, []) is None
