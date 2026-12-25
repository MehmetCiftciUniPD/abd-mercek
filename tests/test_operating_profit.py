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
