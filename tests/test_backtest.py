"""Backtest universe: reused tickers and series without prices while a member."""
from pathlib import Path
import numpy as np
import pandas as pd

import backtest


def frame():
    days = pd.bdate_range('2020-01-01', '2021-12-31')
    px = pd.DataFrame(index=days, dtype=float)
    px['OLD'] = 10.0                                   # departed 2020-06, full history: kept
    px['NEW'] = np.where(days >= '2021-03-01', 5.0, np.nan)   # removed 2020-06, series from 2021: another security
    px['STUB'] = np.nan
    px.loc[days[-1], 'STUB'] = 7.0                     # one quote left after the history was deleted
    px['CUR'] = np.where(days >= '2021-03-01', 3.0, np.nan)   # a current member listed in 2021: never "reused"
    return px


def test_reused_tickers_are_dropped_but_stubs_and_current_members_are_not():
    px = frame()
    names = {c: c for c in px.columns}
    removed = {'OLD': '2020-06-15', 'NEW': '2020-06-15', 'STUB': '2020-06-15'}
    assert backtest.foreign_series(px, names, removed, {'CUR'}, px.index[0]) == ['NEW']
    # A series that starts with the frame (download start) is not evidence of reuse.
    assert backtest.foreign_series(px[['OLD']], names, {'OLD': '2018-01-01'}, set(), px.index[0]) == []


def test_unpriced_counts_only_prices_while_a_member():
    me = frame().resample('ME').last()
    members = lambda t: {'OLD', 'STUB', 'GONE'} if t < pd.Timestamp('2020-07-01') else {'CUR'}
    out = backtest.unpriced_members(me, me.index, members, lambda s: s)
    # STUB has a column but no price while a member; GONE has no column; CUR is priced from 2021-03.
    assert out == {'GONE': 'no_series', 'STUB': 'no_price_while_member'}


def test_nw_t_and_holdout_classes():
    rng = np.random.default_rng(1)
    assert backtest.nw_t(rng.normal(0.01, 0.02, 60)) > 2 and backtest.nw_t(np.zeros(5)) is None
    def rec(ex, q, high=None):
        return {'_ex': np.asarray(ex, float), '_high': np.asarray(ex if high is None else high, float), 'q': q,
                'halves': [{}, {}]}
    good = np.r_[rng.normal(0.02, 0.01, 30), rng.normal(0.02, 0.01, 30)]
    flip = np.r_[rng.normal(0.02, 0.01, 30), rng.normal(-0.01, 0.01, 30)]
    late_only = np.r_[rng.normal(0.0, 0.02, 30), rng.normal(0.03, 0.01, 30)]
    noise = np.tile([0.02, -0.02], 30)                          # zero mean, no effect in either half
    recs = [rec(good, 0.001), rec(flip, 0.01), rec(late_only, 0.01), rec(noise, 0.6), rec(good, 0.001, good - 0.05), rec(good[:12], 0.01)]
    backtest.classify(recs)
    assert [r['class'] for r in recs] == ['Robustness tested', 'In-sample tested', 'In-sample tested', 'Exploratory',
                                         'Out-of-sample tested', 'Insufficient data']
    q = backtest.bh([0.01, 0.04, 0.03, 0.2])
    assert [round(x, 4) for x in q] == [0.04, 0.0533, 0.0533, 0.2]


def test_earnings_causal_quintiles_and_cohort_test():
    import importlib.util as iu
    import pandas as pd
    spec = iu.spec_from_file_location('earnings', Path(__file__).resolve().parents[1] / 'research' / 'earnings.py')
    er = iu.module_from_spec(spec); spec.loader.exec_module(er)
    rng = np.random.default_rng(2)
    n = 600
    days = pd.date_range('2023-01-02', periods=n, freq='D').strftime('%Y-%m-%d')
    sur = rng.normal(0, 0.1, n)
    df = pd.DataFrame({'d': days, 'surprise': sur, 'drift20': 0.2 * sur + rng.normal(0, 0.01, n), 'ab1': sur})
    q = er.causal_quintile(df)
    assert q.iloc[:er.MIN_PRIOR].isna().all() and q.iloc[er.MIN_PRIOR:].between(1, 5).all()
    # Each event's group uses only earlier events: changing a later surprise never changes an earlier group.
    df2 = df.copy(); df2.loc[n - 1, 'surprise'] = 99
    assert er.causal_quintile(df2).iloc[:n - 1].equals(q.iloc[:n - 1])
    df['qc'] = q
    t = er.cohort_test(df, 'drift20', lambda g: g['qc'] == 5, lambda g: g['qc'] == 1, min_n=3)
    assert t['diff'] > 0 and t['t'] > 3 and t['months'] >= 10
    from scipy.stats import t as student
    assert abs(t['p'] - 2 * student.sf(t['t'], t['months'] - 1)) < 2e-3          # not the normal curve: few months
    assert er.cohort_test(df, 'drift20', lambda g: g['qc'] == 5, lambda g: g['qc'] == 1)['months'] == 0     # about six a side a month: left out


def test_sortino_counts_every_day_and_macro_compares_with_the_month_before():
    import pandas as pd
    import risk, macro
    r = pd.Series([0.01, -0.01] * 126)
    assert risk.sortino(r + 0.001) == round(0.001 * 252 / (np.sqrt((0.009 ** 2) / 2) * np.sqrt(252)), 2)
    m = pd.Series([3.7, 3.4, 3.9], index=pd.to_datetime(['2026-08-01', '2026-09-01', '2026-11-01']))      # no October
    assert macro.before(m, m.index[-1]) == (None, 'M')
    m = pd.Series([3.7, 3.4, 3.9], index=pd.to_datetime(['2026-01-01', '2026-02-01', '2026-03-01']))
    assert macro.before(m, m.index[-1]) == (3.4, 'M')
    q = pd.Series([2.0, 2.2, 4.3], index=pd.to_datetime(['2026-01-01', '2026-04-01', '2026-07-01']))
    assert macro.before(q, q.index[-1]) == (2.2, 'Q')


def test_check_departed_ignores_after_removal_and_cuts_spike():
    import numpy as np
    import pandas as pd
    import backtest
    idx = pd.bdate_range('2024-01-01', periods=120)
    rng = np.random.default_rng(3)
    walk = lambda: 50 * np.exp(np.cumsum(0.01 * rng.standard_normal(120)))
    a, b, spy = walk(), walk(), walk()
    a[30] = a[29] * 1.5                       # bad print while a member
    b[100:107] = b[100]                       # frozen closes after removal + grace: ignored
    px = pd.DataFrame({'A': a, 'B': b, 'C': walk()}, index=idx)
    names = {'A': 'A', 'B': 'B', 'C': 'C'}
    removed = {'A': '2024-04-30', 'B': idx[50].date().isoformat()}
    out, rep = backtest.check_departed(px, ['A', 'B'], names, removed, pd.Series(spy, index=idx), lookup=lambda t: {})
    assert set(rep) == {'A'} and rep['A']['cut'] and rep['A']['since'] == idx[31].date().isoformat()
    assert out['A'].first_valid_index() == idx[31] and out['B'].equals(px['B']) and out['C'].equals(px['C'])


def test_check_departed_post_removal_spike_does_not_cut_membership():
    import numpy as np
    import pandas as pd
    import backtest
    idx = pd.bdate_range('2024-01-01', periods=80)
    rng = np.random.default_rng(5)
    a = 50 * np.exp(np.cumsum(0.01 * rng.standard_normal(80)))
    spy = 400 * np.exp(np.cumsum(0.01 * rng.standard_normal(80)))
    k = idx.get_loc(pd.Timestamp('2024-03-04'))
    a[k] = a[k - 1] * 1.5                     # spike after the removal month (removed 2024-02-01)
    px = pd.DataFrame({'A': a}, index=idx)
    out, rep = backtest.check_departed(px, ['A'], {'A': 'A'}, {'A': '2024-02-01'}, pd.Series(spy, index=idx), lookup=lambda t: {})
    assert rep == {} and out['A'].equals(px['A'])
