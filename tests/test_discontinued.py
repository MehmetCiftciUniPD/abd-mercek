"""discontinued: P/E without the profit of businesses sold (offline, figures of 2026-12)."""
import discontinued as d

WHOLE = {'assets': 100.0, 'liabilities': 60.0, 'equity': 39.0}
KMB = {'2026-09-30': 1395e6, '2026-06-30': -60e6, '2026-03-31': 101e6, '2025-12-31': 119e6, '2025-09-30': 110e6}


def test_only_yahoos_own_row_counts():
    got = d.periods({'quarterly': {p: {d.ROW: v} for p, v in KMB.items()}, 'annual': {'2025-12-31': {d.ROW: 0.0}}})
    assert got == {'quarterly': {p: v / 1e6 for p, v in KMB.items()}}
    # MIDD: the row is empty and total less continuing leaves -645 million; not used.
    assert d.periods({'quarterly': {'2025-12-31': {'Net Income': 36.9e6, 'Net Income Continuous Operations': 681.9e6}}}) == {}


def test_kmb_last_four_quarters():
    rec = {'quarterly': {p: {} for p in KMB}, 'discontinued': {'quarterly': {p: v / 1e6 for p, v in KMB.items()}, 'annual': {'2025-12-31': 7.0}}}
    assert d.of(rec) == 1555.0 and d.of(rec, '2025-12-31') == 7.0 and d.of(rec, '2024-12-31') == 0
    assert round(34197 / d.continuing(3302.0, d.of(rec), WHOLE), 1) == 19.6
    assert d.of({'quarterly': rec['quarterly']}) == 0                       # fetched before the field existed


def test_outside_owners_and_missing_profit():
    many = {'assets': 100.0, 'liabilities': 60.0, 'equity': 12.0}             # PAGP
    assert d.continuing(539.0, 1688.0, many) is None and d.continuing(539.0, 20.0, many) == 539.0
    assert d.continuing(None, 5.0, WHOLE) is None and d.continuing(301.0, 454.0, WHOLE) == -153.0
    assert d.continuing(10.0, 3.0, {}) == 7.0


def test_yahoos_eps_can_confirm_the_part_of_the_listed_shares():
    some = {'assets': 100.0, 'liabilities': 50.0, 'equity': 40.0}              # RDWR
    assert d.continuing(13.8, -6.7, some, 20.5) == 20.5
    assert d.continuing(13.8, -6.7, some, 13.8) is None and d.continuing(13.8, -6.7, some) is None


def test_page_and_text_say_roe_holds_the_sale():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    page, card = (root / 'site/page.html').read_text(encoding='utf-8'), (root / 'research/scorecard.py').read_text(encoding='utf-8')
    assert "rec['roeContinuing'] = r(ratio(stays, book_same))" in card
    assert 'yalnızca kalan işle ROE' in page and 'sc.roeContinuing' in page
