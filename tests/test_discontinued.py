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


O, K, X = 'Operating Cash Flow', d.CASH_KEPT, d.CASH_ROW


def test_cash_of_the_sold_part():
    raw = {'annual': {'2025-12-31': {O: 6408e6, K: 6075e6, X: 333e6}},                         # HON
           'quarterly': {'2026-09-30': {O: 117e6, K: 306e6, X: -189e6}, '2026-06-30': {O: 1276e6, K: 1276e6, X: 0.0},
                         '2025-12-31': {O: 1204e6, K: 871e6}, '2025-09-30': {X: 5e6}}}
    assert d.cash_periods(raw) == {'annual': {'2025-12-31': 333.0}, 'quarterly': {'2026-09-30': -189.0, '2025-12-31': 333.0, '2025-09-30': 5.0}}
    # KKR: total and continuing differ, but nothing is reported as discontinued.
    assert d.cash_periods({'quarterly': {'2026-09-30': {O: 2144e6, K: 1063.5e6}}}) == {}
    assert d.cash_periods({'quarterly': {'2026-09-30': {O: 2144e6, d.ROW: 9e6}}}) == {}


def test_free_cash_of_the_part_that_stays():
    q = {'2026-09-30': (56.0, -66.0, -10.0), '2026-06-30': (531.0, -59.0, 472.0), '2026-03-31': (509.0, -57.0, 452.0),
         '2025-12-31': (870.0, -59.0, 811.0), '2025-09-30': (999.0, 0.0, 999.0)}
    rec = {'quarterly': {p: dict(zip(('ocf', 'capex', 'fcf'), v)) for p, v in q.items()},      # CCI
           'annual': {'2025-12-31': {'ocf': 3057.0, 'capex': -180.0, 'fcf': 2877.0}},
           'discontinuedCash': {'quarterly': {'2026-06-30': -105.0, '2026-03-31': 213.0, '2025-12-31': 288.0, '2025-09-30': 900.0},
                                'annual': {'2025-12-31': 1185.0}}}
    assert d.free_cash(rec, {'fcf': 1725.0}) == (1329.0, 396.0, 0)
    assert d.free_cash(rec, {'fcf': 2877.0}, '2025-12-31') == (1692.0, 1185.0, 0)
    assert d.free_cash({'quarterly': rec['quarterly']}, {'fcf': 1725.0}) == (1725.0, 0, 0)          # nothing reported
    assert d.free_cash(rec, {'fcf': None}) == (None, 0, 0)


def test_more_free_than_operating_cash_without_capex_is_no_figure():
    def rec(capex, fcf):
        return {'quarterly': {'2026-09-30': {'ocf': 117.0, 'capex': capex, 'fcf': fcf}, '2026-06-30': {'ocf': 1276.0, 'capex': -315.0, 'fcf': 961.0},
                              '2026-03-31': {'ocf': -650.0, 'capex': -223.0, 'fcf': -873.0}, '2025-12-31': {'ocf': 1204.0, 'capex': -58.0, 'fcf': 1146.0}}}
    assert d.free_cash(rec(None, 286.0), {'fcf': 1520.0}) == (None, 0, 0)                            # HON
    assert d.free_cash(rec(None, 90.0), {'fcf': 1520.0}) == (1520.0, 0, 0)                           # spending under another name
    assert d.free_cash(rec(8.0, 125.0), {'fcf': 20.0}) == (20.0, 0, 0)                               # net of sales (LEN)
    assert d.free_cash(rec(None, 125.0), {'fcf': 1520.0}) == (1520.0, 0, 0)                          # small beside the year


def test_cash_is_not_taken_off_when_a_quarter_is_not_divided():
    qs = ['2026-09-30', '2026-06-30', '2026-03-31', '2025-12-31']
    rec = {'quarterly': {p: {'ocf': 500.0, 'capex': -100.0, 'fcf': 400.0} for p in qs}, 'discontinuedCash': {'quarterly': {'2026-06-30': -133.0}}}
    assert d.free_cash(rec, {'fcf': 1600.0}) == (1600.0, 0, 133.0)                                 # APTV
    rec['discontinuedCash'] = {'quarterly': {'2026-09-30': -456.0, '2025-12-31': 926.0}, 'annual': {'2025-12-31': 926.0}}
    assert d.free_cash(rec, {'fcf': 1600.0}) == (1600.0, 0, 1382.0)                                  # OXY: the year's figure


def test_spending_that_was_never_taken_off():
    def rec(*rows):
        return {'quarterly': {f'2026-0{9 - i}-30': dict(zip(('ocf', 'capex', 'fcf'), r)) for i, r in enumerate(rows)}}
    enlt = rec((104.3, -756.7, -652.4), (84.5, -723.5, -639.0), (100.3, None, 100.3), (120.2, -648.9, -528.7))
    assert d.free_cash(enlt, {'fcf': -1719.8}) == (None, 0, 0)
    light = rec((93.5, -3.4, 90.1), (-165.7, -4.1, -169.8), (170.1, None, 170.1), (101.7, -17.3, 84.4))    # ALKS
    assert d.free_cash(light, {'fcf': 174.8}) == (174.8, 0, 0)
    assert d.free_cash(rec((76.7, None, 76.7), (92.4, None, 92.4)), {'fcf': 169.1}) == (169.1, 0, 0)       # no spending known
