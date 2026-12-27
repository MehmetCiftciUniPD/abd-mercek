"""Altman Z: the newest balance sheet with the same basis's operating income."""
import scorecard as sc

SHEET = {'currentAssets': 300.0, 'currentLiabilities': 100.0, 'retained': 200.0, 'liabilities': 500.0, 'assets': 1000.0}


def test_terms_and_missing_rows():
    # 1.2 x 0.2 + 1.4 x 0.2 + 3.3 x 0.1 + 0.6 x 2 + 0.8
    assert sc.altman(SHEET, {'revenue': 800.0, 'ebit': 900.0}, 100.0, 1000.0) == 2.85
    assert sc.altman({**SHEET, 'retained': None}, {'revenue': 800.0}, 100.0, 1000.0) is None
    assert sc.altman(SHEET, {'revenue': 800.0}, None, 1000.0) is None
    assert sc.altman(SHEET, {'revenue': 800.0}, 100.0, None) is None


def test_zones():
    assert [sc.zone(z) for z in (None, 1.8, 1.81, 2.99, 3.0)] == [None, 0, 1, 1, 2]
