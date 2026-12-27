"""missing_quarter: the quarter Yahoo leaves out (offline; BA's figures of 2026-12, dollars)."""
import missing_quarter as m
import vintages

M = 1e6


def q(net, start, ocf, change, opening, closing, fx=0.0, **more):
    return {m.NET: net * M, m.WHOLE: net * M, m.START: start * M, m.OPERATING: ocf * M, m.CHANGE: change * M, m.FX: fx * M,
            m.OPEN: opening * M, m.CLOSE: closing * M, 'Diluted EPS': 1.0, **{k.replace('_', ' '): v * M for k, v in more.items()}}


def proven():
    """September, March, December and the quarter before; June, with a loss of 271 million, is only in the total."""
    quarterly = {'2026-09-30': q(-203, -203, 1200, 100, 6000, 6100), '2026-03-31': q(-90, -90, -179, -1000, 9202, 8202),
                 '2025-12-31': q(7874, 7874, 1331, 2000, 7202, 9202), '2025-09-30': q(-5424, -5424, 1123, 500, 6702, 7202)}
    quarterly['2026-09-30']['Cost Of Revenue'] = 20 * M
    income = {m.NET: 7310 * M, m.WHOLE: 7310 * M, 'Cost Of Revenue': 80 * M, 'Diluted EPS': 9.0}
    cash = {m.START: 7310 * M, m.OPERATING: 4012 * M, m.CHANGE: (100 - 2203 - 1000 + 2000) * M, m.FX: 1 * M, m.OPEN: 1.0, m.CLOSE: 2.0}
    return quarterly, {'end': '2026-09-30', 'income': income, 'cash': cash}


def test_the_missing_quarter_is_the_total_less_the_other_three():
    quarterly, trailing = proven()
    raw = {'quarterly': quarterly, 'trailing': trailing}
    assert m.gap(quarterly) and m.window(quarterly, m.NET) == ['2026-09-30', None, '2026-03-31', '2025-12-31']
    out, added = m.fill(raw)
    june = out['quarterly']['2026-06-30']
    assert added == {'2026-06-30': ['cash', 'income']} and june[m.NET] == -271 * M
    assert june[m.OPERATING] == (4012 - 1200 + 179 - 1331) * M
    assert not any('EPS' in k or 'Position' in k for k in june) and 'Cost Of Revenue' not in june   # not a sum; not in every other quarter
    assert '2026-06-30' not in quarterly                                                          # the input stays


def test_an_unproven_total_is_not_used():
    quarterly, trailing = proven()
    wrong = {**trailing, 'cash': {**trailing['cash'], m.CHANGE: 0.0}}
    assert m.fill({'quarterly': quarterly, 'trailing': wrong})[1] == {}                          # nor the income: nothing to check it with
    other = {**trailing, 'income': {**trailing['income'], m.NET: 9000 * M, m.WHOLE: 9000 * M}}
    assert m.fill({'quarterly': quarterly, 'trailing': other})[1] == {'2026-06-30': ['cash']}
    assert m.fill({'quarterly': quarterly, 'trailing': {**trailing, 'end': '2026-06-30'}})[1] == {}
    assert m.fill({'quarterly': quarterly})[1] == {}


def test_only_one_missing_quarter_of_a_quarterly_reporter():
    quarterly, _ = proven()
    whole = {**quarterly, '2026-06-30': q(-271, -271, 1, -2203, 8202, 6000)}
    assert not m.gap(whole)
    assert not m.gap({p: quarterly[p] for p in ('2026-09-30', '2026-03-31')})                    # two missing
    assert not m.gap({}) and not m.gap({'2026-06-30': q(1, 1, 1, 1, 1, 1), '2025-12-31': q(1, 1, 1, 1, 1, 1)})
    shifted = {'2026-09-26': 1, '2026-03-28': 1, '2025-12-27': 1}                                  # a 52/53-week year
    assert m.window({p: quarterly['2026-03-31'] for p in shifted}, m.NET) == ['2026-09-26', None, '2026-03-28', '2025-12-27']


def test_other_forms_of_the_same_proof():
    quarterly, trailing = proven()
    flows = {'Investing Cash Flow': -10 * M, 'Financing Cash Flow': -5 * M}
    for rows in quarterly.values():
        rows.update({k: 0.0 for k in flows})
        del rows[m.CHANGE]
    cash = {**trailing['cash'], **flows}
    del cash[m.CHANGE]
    cash[m.OPERATING] += (-2203 + 15 - (4012 - 1200 + 179 - 1331)) * M                              # the three flows add up to the change
    assert m.fill({'quarterly': quarterly, 'trailing': {**trailing, 'cash': cash}})[1] == {'2026-06-30': ['cash', 'income']}
    quarterly, trailing = proven()
    income = {**trailing['income'], m.WHOLE: 7400 * M, m.GROUP: 7310 * M}
    for rows in quarterly.values():
        rows[m.GROUP] = rows[m.WHOLE]
    assert m.fill({'quarterly': quarterly, 'trailing': {**trailing, 'income': income}})[1] == {'2026-06-30': ['cash', 'income']}


def test_a_quarter_with_cash_flow_but_no_income():
    quarterly, trailing = proven()
    quarterly['2026-06-30'] = {k: v for k, v in q(0, -271, 5, -2203, 8202, 6000).items() if k not in (m.NET, m.WHOLE)}
    out, added = m.fill({'quarterly': quarterly, 'trailing': trailing})
    assert added == {'2026-06-30': ['income']} and out['quarterly']['2026-06-30'][m.OPERATING] == 5 * M


def test_a_derived_quarter_is_not_stored_as_a_version():
    store = {}
    vintages.record(store, {'A': {'fetched': '2026-12-27T00:00:00+00:00', 'annual': {}, 'derivedQuarter': {'2026-06-30': ['cash']},
                                  'quarterly': {'2026-06-30': {'netIncome': 1.0}, '2026-03-31': {'netIncome': 2.0}}}})
    assert list(store['A']['quarterly']) == ['2026-03-31']
