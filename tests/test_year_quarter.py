"""The quarter that ends a fiscal year when Yahoo's rows for it are not that quarter's (year_quarter.py)."""
import copy
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'research'))
import macro
import prices
import share_basis
import year_quarter

Q = ['2025-09-30', '2025-12-31', '2026-03-31', '2026-06-30', '2026-09-30']


def rec(revenue, gross=None, year=4743.2, known=5265.3, sector='Industrials'):
    q = {p: {'revenue': r, 'grossProfit': (gross or [r / 2 for r in revenue])[i], 'ebitda': 10.0, 'netIncome': 5.0}
         for i, (p, r) in enumerate(zip(Q, revenue))}
    return {'currency': 'USD', 'info': {'marketCap': known * 1e6 * 2, 'priceToSalesTrailing12Months': 2.0, 'sector': sector}, 'quarterly': q,
            'annual': {Q[1]: {'revenue': year, 'grossProfit': year * 0.6}}, 'ttm': {'end': Q[-1], 'revenue': sum(revenue[1:]), 'grossProfit': 1.0, 'ebitda': 40.0, 'netIncome': 20.0}}


def test_whole_year_in_a_quarter_is_taken_from_yahoos_trailing_revenue():
    r = rec([1291.9, 4743.2, 1308.3, 1334.8, 1282.3])            # SNA
    before = copy.deepcopy(r['quarterly'])
    assert year_quarter.repair(r) == {'end': Q[1], 'whole': ['revenue'], 'revenue': 1339.9}
    assert r['ttm']['revenue'] == 5265.3 and r['quarterly'] == before
    assert year_quarter.repair(r)['revenue'] == 1339.9 and r['ttm']['revenue'] == 5265.3      # again: the same


def test_whole_year_without_a_usable_trailing_revenue_is_left_empty():
    r = rec([1291.9, 4743.2, 1308.3, 1334.8, 1282.3], known=4200)
    assert 'revenue' not in year_quarter.repair(r) and r['ttm']['revenue'] is None
    r = rec([97, 1968.4, 146.3, 744.3, 209], year=1968.4, known=834)  # ATLC: the quarter before is small, Yahoo's own total tells
    assert year_quarter.repair(r)['whole'] == ['revenue'] and r['ttm']['revenue'] is None


def test_split_up_company_has_no_trailing_operating_rows():
    r = rec([4929, 22739, 9143, 9719, 4994], year=37442, known=37744)      # HON
    assert year_quarter.repair(r)['mixed'] and r['ttm']['revenue'] is None and r['ttm']['ebitda'] is None and r['ttm']['netIncome'] == 20.0
    r = rec([3072, -1871, 1681, 1819, 1868], year=6849, known=7061)        # DD
    assert year_quarter.repair(r)['mixed']


def test_a_sale_after_the_year_shows_in_the_discontinued_rows():
    sold = {'quarterly': {Q[4]: -0.2, Q[0]: 31.0}}
    r = rec([447, 1091, 423, 437, 431], year=2393, known=2365)             # PPLI: Yahoo's own total counts it too
    assert year_quarter.repair(r) == {}
    r['discontinued'] = sold
    assert year_quarter.repair(r)['mixed'] and r['ttm']['revenue'] is None
    r = rec([447, 1091, 423, 437, 431], year=2393, known=2365)
    r['discontinued'] = {'quarterly': {Q[4]: -0.2, '2025-06-30': -6.6}}    # VFS: the quarter before the year's end is not restated
    assert year_quarter.repair(r) == {}
    r = rec([1000, 1480, 1000, 1000, 1000], year=4480, known=4480)         # FWONA: sold within the year, a strong season
    r['discontinued'] = {'annual': {Q[1]: -41.0}, 'quarterly': {Q[0]: -50.0}}
    assert year_quarter.repair(r) == {}
    r = rec([100] * 5, [52, -56, 52, 52, 52], year=400, known=400)         # HLIT: revenue agrees, costs are of two businesses
    r['discontinued'] = sold
    assert year_quarter.repair(r)['operating'] and r['ttm']['ebitda'] is None and r['ttm']['revenue'] == 400


def test_operating_income_above_the_gross_profit_is_left_out():
    r = rec([807, 824, 812, 883, 1006], [351, 361, 381, 420, 500], year=3197, known=3524)      # ENTG
    for p, v in zip(Q, (123, 569, 142, 160, 231)):
        r['quarterly'][p]['operating'] = v
    assert year_quarter.repair(r) == {'end': Q[1], 'operating': ['operating']} and r['ttm']['operating'] is None and r['ttm']['ebitda'] == 40.0


def test_a_strong_season_and_a_quarter_yahoo_already_counts_are_no_split_up():
    r = rec([1000, 2500, 1000, 1000, 1000], year=5500, known=5500)
    assert year_quarter.repair(r) == {} and r['ttm']['revenue'] == 5500 and 'yearQuarter' not in r
    r = rec([602.5, 1041.9, 475.2, 464.9, 649.8], year=2262.8, known=2334)  # FLNC
    r['newerQuarter'] = {'end': '2026-12-31'}
    assert year_quarter.repair(r) == {}


def test_costs_classified_otherwise_leave_no_gross_profit():
    r = rec([100] * 5, [52, -56, 52, 52, 52], year=400, known=400)         # HLIT
    assert year_quarter.repair(r) == {'end': Q[1], 'gross': True} and r['ttm']['grossProfit'] is None and r['ttm']['revenue'] == 400
    r = rec([100] * 5, [40, 47, 88, 93, 89], year=400, known=400)          # IOND: the margin rose for good
    assert year_quarter.repair(r) == {}


def test_count_from_after_the_balance_sheet_is_not_the_quarters():
    q = {'2026-09-30': {'sharesOut': 54.47, 'shares': 30.67, 'equity': 721.0}, '2026-06-30': {'sharesOut': 30.67, 'shares': 30.7}}
    r = {'info': {'priceToBook': 1.2045, 'currentPrice': 28.3}, 'quarterly': q, 'annual': {}}      # THRM
    assert share_basis.count_at(r, '2026-09-30') == 30.67
    r['info']['priceToBook'] = 2.14                                         # Yahoo counts all of them too: a real count
    assert share_basis.count_at(r, '2026-09-30') == 54.47


def test_five_quarterly_payments_in_a_year_count_as_four():
    d = pd.Series([0.89] * 5, index=pd.to_datetime(['2026-01-02', '2026-03-06', '2026-05-15', '2026-08-21', '2026-11-20']))      # FERG
    assert prices.paid_per_share(d, pd.Timestamp('2026-12-24')) == 3.56
    special = pd.concat([d.iloc[1:], pd.Series([5.0], index=[pd.Timestamp('2026-09-01')])]).sort_index()
    assert prices.paid_per_share(special, pd.Timestamp('2026-12-24')) == 8.56


def test_a_month_without_a_price_survey_stays_empty():
    s = pd.Series(range(100, 126), index=pd.date_range('2024-11-01', periods=26, freq='MS'), dtype=float)
    s['2025-10-01'] = float('nan')
    out = macro.change(s, 12, True)
    assert pd.Timestamp('2026-10-01') not in out.index and round(out['2026-11-01'], 6) == round((124 / 112 - 1) * 100, 6)
