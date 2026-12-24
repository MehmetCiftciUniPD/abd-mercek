"""listed_part: market value of the listed shares of Up-C / UPREIT companies (offline, figures of 2026-12)."""
import listed_part as lp

BAL = {'assets': 243235.0, 'liabilities': 219984.0, 'equity': 6215.0}                        # IBKR
INFO = {'marketCap': 138642e6, 'sharesOutstanding': 453.1e6, 'currentPrice': 81.37}


def test_ibkr_counts_only_the_listed_shares():
    p = lp.listed(INFO, BAL, {'netIncome': 1177.0, 'eps': 2.6}, 453.1)
    assert round(p['mcap'] / 1177, 1) == 31.3 and round(p['mcap'] / 6215, 2) == 5.93 and p['eps'] and p['book']
    old = {k: v for k, v in INFO.items() if k != 'currentPrice'}
    assert lp.listed({**old, 'trailingPE': 32.29, 'trailingEps': 2.52}, BAL, {}, 453.1)['eps']   # price of the same day
    assert lp.listed(old, BAL, {}, 453.1, close=81.0)['mcap'] == 81.0 * 453.1


def test_ordinary_companies_keep_the_market_cap():
    whole = {'assets': 100.0, 'liabilities': 60.0, 'equity': 39.0}
    assert lp.listed(INFO, whole, {}, 453.1) is None                                          # minority 2.5%
    assert lp.listed({**INFO, 'marketCap': 453.1e6 * 81.37}, BAL, {}, 453.1) is None         # subsidiaries only, no units
    assert lp.listed(INFO, {**BAL, 'assets': None}, {}, 453.1) is None
    assert lp.listed(INFO, BAL, {}, None) is None
    assert lp.listed({**INFO, 'currentPrice': None}, BAL, {}, 453.1) is None


def test_count_choice_and_unusable_figures():
    # HLNE: 55.84 million on the balance sheet include a voting class; EPS follows the 44 million listed ones.
    p = lp.listed({'marketCap': 5101e6, 'sharesOutstanding': 44e6, 'currentPrice': 75.46}, {'assets': 100, 'liabilities': 40, 'equity': 31},
                  {'netIncome': 282.6, 'eps': 6.74}, 55.84)
    assert round(p['mcap'] / 282.6, 1) == 11.7
    assert lp.listed(INFO, BAL, {'netIncome': 1177.0, 'eps': 1.0}, 453.1)['eps'] is False       # profit from before the IPO
    assert lp.listed(INFO, {'assets': 2219.5, 'liabilities': 181.6, 'equity': 0.3}, {}, 453.1)['book'] is False   # XE


def test_dividends_follow_the_base_that_agrees_with_yahoo():
    part = {'mcap': 15510.0}
    assert lp.payout_base(part, 40149.0, 960.0, 1.52) == 40149.0                              # TKO: units paid too
    assert lp.payout_base({'mcap': 36869.0}, 138642.0, 151.0, 0.75) == 36869.0                # IBKR
    assert lp.payout_base(part, 40149.0, 960.0, 0.0) == 40149.0 and lp.payout_base(None, 5.0, 1.0, 2.0) == 5.0
