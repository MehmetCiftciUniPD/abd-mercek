"""common_profit: income rows of Yahoo that contradict each other (offline, figures of 2026-12)."""
import common_profit as c

Q = '2026-09-30'


def rows(net, common, other=None, back=None, diluted=None, preferred=None):
    return {k: v for k, v in ((c.NET, net), (c.COMMON, common), (c.OTHER, other), (c.BACK, back), (c.DILUTED, diluted),
                              (c.PREFERRED, preferred)) if v is not None}


def test_dividends_of_the_common_shares_are_put_back():
    raw = {'quarterly': {Q: rows(85.3, -260.0, 320.0, 307.3, 47.2, 25.3), '2025-09-30': rows(288.9, 5.7, 257.9, None, 252.9, 25.3)},
           'annual': {'2025-12-31': rows(527.4, -602.0, 1028.1, 985.5, 383.5, 101.2)}}
    got, fixed = c.repair(raw)
    assert fixed == {'annual': ['2025-12-31'], 'quarterly': ['2025-09-30', Q]}
    assert round(got['quarterly'][Q][c.COMMON], 1) == 60.0 and round(got['annual']['2025-12-31'][c.COMMON], 1) == 426.2
    assert raw['quarterly'][Q][c.COMMON] == -260.0


def test_real_adjustments_stay():
    for r in (rows(39.4, 20.5, 18.9, 18.9, 39.4),                     # SKWD
              rows(99.6, 76.5, 23.1, 81.9, 158.4),                    # TPG
              rows(84.4, 193.8, -109.4, -114.8, 79.0),                # CARG
              rows(2.4, -2.4, 4.8, None, -2.4),                       # BAND: not added back
              rows(-4276.0, -4382.0, -565.0, None, -4382.0, 671.0), rows(10.0, 10.0)):
        assert c.repair({'annual': {'2025-12-31': r}})[1] == {}


def test_a_loss_has_no_positive_eps():
    rec = {'quarterly': {Q: {'netIncome': -32.0, 'eps': -0.4}, '2025-12-31': {'netIncome': -200.7, 'eps': 2.9},
                         '2025-09-30': {'netIncome': 31.6, 'eps': -0.22}, '2025-06-30': {'netIncome': None, 'eps': 1.0}},
           'annual': {'2025-12-31': {'netIncome': -5.0, 'eps': None}}}
    assert c.eps_against(rec) == {'quarterly': ['2025-12-31']} and c.ttm_eps_wrong(rec)
    assert not c.ttm_eps_wrong({'quarterly': {**{f'2026-0{k}-01': {'netIncome': 1.0, 'eps': 1.0} for k in range(1, 5)}, '2025-01-01': {'netIncome': -1.0, 'eps': 1.0}}})


def test_a_zero_that_eps_disproves():
    raw = {'quarterly': {'2026-06-30': rows(249.3e6, 0.0, 249.3e6, None, 0.0)}}                               # CENX
    found = c.zeros(raw)
    assert found == {'quarterly': {'2026-06-30': 249.3}}
    rec = {'quarterly': {'2026-06-30': {'netIncome': 0.0, 'eps': 2.39, 'shares': 104.8}}, 'oneoff': {'quarterly': {'2026-06-30': [-100.0, None]}}}
    assert c.fill_zeros(rec, found) and rec['quarterly']['2026-06-30']['netIncome'] == 249.3
    assert rec['commonFixed'] == {'quarterly': ['2026-06-30']} and rec['oneoff']['quarterly']['2026-06-30'][0] == 149.3
    for eps in (0.0, None, 0.4):                                                                                # TKO 2022, unknown, other size
        rec = {'quarterly': {'2026-06-30': {'netIncome': 0.0, 'eps': eps, 'shares': 104.8}}}
        assert not c.fill_zeros(rec, found) and 'commonFixed' not in rec
