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


def stored(**periods):
    """Store entry with one version per quarter, seen before Yahoo dropped the rows."""
    return {'quarterly': {p: [{'seen': '2026-11-28', 'kind': 'new', 'values': v}] for p, v in periods.items()}}


def test_held_figures_come_from_the_same_period_in_the_store():
    q = {d: {**BASE, 'Cost Of Revenue': 318.8 * M} for d in ('2025-12-31', '2026-03-31', '2026-06-30', '2026-09-30')}
    rec = f.normalize('X', {**raw(BASE), 'quarterly': q})
    assert rec['ttm']['eps'] is None
    entry = stored(**{'2025-12-31': {'eps': 0.1, 'shares': 80.0}, '2026-03-31': {'eps': 0.2, 'shares': 81.0},
                      '2026-06-30': {'eps': -0.3, 'shares': 82.0}})          # the newest quarter was never seen with EPS
    f.hold(rec, entry)
    assert rec['quarterly']['2026-03-31']['eps'] == 0.2
    assert rec['quarterly']['2026-09-30']['eps'] is None               # nothing stored for it: stays null
    assert rec['held']['quarterly']['2026-06-30'] == {'eps': '2026-11-28', 'shares': '2026-11-28'}
    assert rec['ttm']['eps'] is None                                   # one quarter still missing: no TTM EPS
    assert rec['ttm']['shares'] is None


def test_held_never_replaces_a_figure_yahoo_returns():
    rec = f.normalize('X', raw({**BASE, 'Diluted EPS': -0.64}))
    entry = {'annual': {'2025-12-31': [{'seen': '2026-11-28', 'kind': 'new', 'values': {'eps': -0.5, 'shares': 60.18}}]}}
    f.hold(rec, entry)
    assert rec['annual']['2025-12-31']['eps'] == -0.64
    assert rec['annual']['2025-12-31']['shares'] == 60.18
    assert rec['held'] == {'annual': {'2025-12-31': {'shares': '2026-11-28'}}}
    assert 'held' not in f.hold(f.normalize('Y', raw(BASE)), None)


def test_marks_of_a_carried_over_record_are_kept():
    rec = f.normalize('X', raw(BASE))
    rec['held'] = {'quarterly': {'2025-09-30': {'eps': '2026-11-28'}}}
    entry = {'annual': {'2025-12-31': [{'seen': '2026-11-28', 'kind': 'new', 'values': {'eps': -0.64}}]}}
    f.hold(rec, entry)
    assert rec['held'] == {'quarterly': {'2025-09-30': {'eps': '2026-11-28'}}, 'annual': {'2025-12-31': {'eps': '2026-11-28'}}}


def oprev_record(values):
    """A biotech-like company: Operating Revenue is its only revenue row (no gross profit, no cost of revenue)."""
    rows = {k: v for k, v in BASE.items() if k != 'Gross Profit'}
    q = {d: {**rows, 'Operating Revenue': v * M} for d, v in values.items()}
    return f.normalize('X', {**raw(rows), 'annual': {}, 'quarterly': q})


QS = ('2025-12-31', '2026-03-31', '2026-06-30', '2026-09-30')


def test_operating_revenue_used_where_it_matched_the_stored_total():
    # 2026-12-09 BEAM: Operating Revenue equalled the old Total Revenue in 9 of 9 periods
    rec = oprev_record(dict(zip(QS, (30.0, 31.5, 40.2, 55.0))))
    f.hold(rec, stored(**{QS[0]: {'revenue': 30.0}, QS[1]: {'revenue': 31.5}, QS[2]: {'revenue': 40.2}}))
    assert [rec['quarterly'][q]['revenue'] for q in QS] == [30.0, 31.5, 40.2, 55.0]
    assert rec['basis'] == {'quarterly': {QS[3]: {'revenue': 'Operating Revenue'}}}   # the new quarter
    assert rec['held']['quarterly'][QS[0]]['revenue'] == '2026-11-28'                  # stored ones are held
    assert rec['ttm']['revenue'] == 156.7
    assert '_oprev' not in rec


def test_operating_revenue_not_used_where_it_is_another_line():
    # PAYO: Operating Revenue 813.4 is not its total revenue; old periods keep the stored total, the new one stays null
    rec = oprev_record(dict(zip(QS, (250.0, 260.0, 270.0, 280.0))))
    f.hold(rec, stored(**{QS[0]: {'revenue': 262.1}, QS[1]: {'revenue': 270.4}, QS[2]: {'revenue': 281.9}}))
    assert rec['quarterly'][QS[0]]['revenue'] == 262.1
    assert rec['quarterly'][QS[3]]['revenue'] is None and 'basis' not in rec


def test_operating_revenue_needs_two_matching_periods():
    rec = oprev_record(dict(zip(QS, (30.0, 31.5, 40.2, 55.0))))
    f.hold(rec, stored(**{QS[2]: {'revenue': 40.2}}))
    assert rec['quarterly'][QS[3]]['revenue'] is None
    rec = oprev_record(dict(zip(QS, (30.0, 31.5, 40.2, 55.0))))
    f.hold(rec, None)
    assert rec['quarterly'][QS[3]]['revenue'] is None and '_oprev' not in rec


def test_revenue_stored_after_yahoo_dropped_it_is_neither_held_nor_evidence():
    rec = oprev_record(dict(zip(QS, (30.0, 31.5, 40.2, 55.0))))
    entry = stored(**{QS[0]: {'revenue': 30.0}, QS[1]: {'revenue': 31.5}, QS[2]: {'revenue': 40.2}})
    # 2026-12-06: another line was stored for QS[0]; 2026-12-10: the value filled for QS[3] on an earlier run
    entry['quarterly'][QS[0]].append({'seen': '2026-12-06', 'kind': 'revised', 'values': {'revenue': 99.0}})
    entry['quarterly'][QS[3]] = [{'seen': '2026-12-10', 'kind': 'new', 'values': {'revenue': 55.0}}]
    f.hold(rec, entry)
    assert rec['quarterly'][QS[0]]['revenue'] == 30.0                         # the Total Revenue seen before 12-05
    assert rec['basis'] == {'quarterly': {QS[3]: {'revenue': 'Operating Revenue'}}}   # filled again, still labelled
    assert QS[3] not in rec['held']['quarterly']


def test_zero_revenue_quarters_are_not_evidence():
    # CLDX-like: stored quarters of 0.0 would "match" any line
    rec = oprev_record(dict(zip(QS, (0.0, 0.0, 0.1, 5.0))))
    f.hold(rec, stored(**{QS[0]: {'revenue': 0.0}, QS[1]: {'revenue': 0.0}, QS[2]: {'revenue': 0.0}}))
    assert rec['quarterly'][QS[3]]['revenue'] is None and 'basis' not in rec
