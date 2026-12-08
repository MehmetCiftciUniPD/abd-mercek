"""fundamentals.normalize: fallbacks when Yahoo leaves out Total Revenue, EBITDA and EPS (from 2026-12-05)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'research'))
import fundamentals as f  # noqa: E402

M = 1e6


def raw(rows, sector='Technology'):
    return {'fetched': '2026-12-08T07:54:47+00:00', 'info': {'sector': sector, 'currency': 'USD'},
            'annual': {'2025-12-31': rows}, 'quarterly': {}}


BASE = {'Gross Profit': 136.9 * M, 'Operating Income': -49.7 * M, 'EBIT': -43.2 * M, 'Reconciled Depreciation': 27.7 * M,
        'Net Income Common Stockholders': -38.2 * M, 'Total Assets': 1168.4 * M}


def year(rows, sector='Technology'):
    return f.normalize('X', raw(rows, sector))['annual']['2025-12-31']


def test_reported_rows_win():
    got = year({**BASE, 'Total Revenue': 455.7 * M, 'Cost Of Revenue': 318.8 * M, 'Operating Revenue': 400.0 * M,
                'EBITDA': -15.5 * M, 'Normalized EBITDA': -17.5 * M, 'Diluted EPS': -0.64})
    assert (got['revenue'], got['ebitda'], got['eps']) == (455.7, -15.5, -0.64)


def test_missing_rows_use_yahoos_own_sums_not_other_lines():
    # 2026-12-08 AAOI: no Total Revenue / EBITDA / Diluted EPS; Operating Revenue and Normalized EBITDA still there
    got = year({**BASE, 'Cost Of Revenue': 318.8 * M, 'Operating Revenue': 400.0 * M, 'Normalized EBITDA': -17.5 * M})
    assert got['revenue'] == 455.7            # gross profit + cost of revenue, not operating revenue
    assert got['ebitda'] == -15.5             # EBIT + depreciation, not normalized EBITDA
    assert got['eps'] is None and got['shares'] is None


def test_operating_revenue_only_for_financials():
    rows = {**BASE, 'Operating Revenue': 181847.0 * M}
    del rows['Gross Profit']
    assert year(rows, 'Financial Services')['revenue'] == 181847.0
    assert year(rows)['revenue'] is None      # e.g. EXPO: operating revenue 536.8 against a total of 582.0


def test_no_ebitda_where_yahoo_shows_none():
    # banks: Yahoo gives neither EBITDA nor Normalized EBITDA; EBIT + depreciation is not made up for them
    assert year(BASE, 'Financial Services')['ebitda'] is None
    rows = {**BASE, 'Normalized EBITDA': -17.5 * M}
    del rows['Reconciled Depreciation']
    assert year(rows)['ebitda'] is None


def test_financial_with_gross_profit_uses_the_sum_first():
    rows = {**BASE, 'Cost Of Revenue': 318.8 * M, 'Operating Revenue': 400.0 * M}
    assert year(rows, 'Financial Services')['revenue'] == 455.7
    assert year({**BASE, 'Cost Of Revenue': 0.0})['revenue'] == 136.9      # a zero row is a value, not a gap


def test_quarters_and_ttm_use_the_same_fallbacks():
    q = {d: {**BASE, 'Cost Of Revenue': 318.8 * M, 'Normalized EBITDA': -17.5 * M}
         for d in ('2025-12-31', '2026-03-31', '2026-06-30', '2026-09-30')}
    rec = f.normalize('X', {**raw(BASE), 'quarterly': q})
    assert rec['ttm']['revenue'] == round(4 * 455.7, 1)
    assert rec['ttm']['ebitda'] == round(4 * -15.5, 1)
    assert rec['ttm']['eps'] is None
