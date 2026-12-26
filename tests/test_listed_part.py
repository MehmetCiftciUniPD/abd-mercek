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


def test_shares_issued_after_the_balance_sheet():
    kmb = {'marketCap': 63104e6, 'sharesOutstanding': 613.7e6}
    assert round(lp.before_issue(kmb, 332.56, 333.7, 102.5)['mcap']) == 34196
    assert lp.before_issue({**kmb, 'sharesOutstanding': 340e6, 'marketCap': 34960e6}, 332.56, 333.7, 102.5) is None      # small issue
    # Two classes: Yahoo's count holds one, its market cap both, so the price it implies is not the share price.
    assert lp.before_issue({'marketCap': 1000e6, 'sharesOutstanding': 60e6}, 50.0, 51.0, 10.0) is None
    # Counts in another unit: BRK.B in class A shares, GMAB's ADR. Without a diluted average a large gap gives no multiple.
    assert lp.before_issue({'marketCap': 1241080e6, 'sharesOutstanding': 1403.8e6}, 1.42, 2157.2, 884.0) is None
    gmab = {'marketCap': 31921e6, 'sharesOutstanding': 618.6e6}
    assert lp.before_issue(gmab, 61.49, 620.7, 51.6) is None
    assert lp.before_issue(gmab, 61.49, None, 51.6) == {'mcap': None}
    assert lp.before_issue(kmb, None, 333.7, 102.5) is None and lp.before_issue(kmb, 332.56, 333.7, None) is None


def test_stale_count_and_split_are_not_an_issue():
    # SITM: 79.5 million repeated from June, diluted 93.5, 90.6 now; Yahoo's book value is per 90.6 million shares.
    sitm = {'marketCap': 15873e6, 'sharesOutstanding': 90.6e6, 'priceToBook': 4.5438}
    assert lp.before_issue(sitm, 79.53, 93.51, 175.2, equity=3493.0) is None
    kymr = {'marketCap': 15732e6, 'sharesOutstanding': 98.8e6, 'priceToBook': 8.4188}      # book value confirms 85.3
    assert round(lp.before_issue(kymr, 85.33, 100.1, 159.2, equity=1614.5)['mcap']) == 13587
    split = {'marketCap': 15000e6, 'sharesOutstanding': 150e6}
    assert lp.before_issue(split, 100.0, 100.0, 100.0, ratios=[1.5]) is None
    assert lp.before_issue(split, 100.0, 100.0, 100.0, ratios=[8.0])['mcap'] == 10000.0


def test_newest_balance_sheet_with_annual_flows(monkeypatch):
    import scorecard as sc
    year = {'revenue': 100.0, 'netIncome': 10.0, 'assets': 300.0, 'liabilities': 200.0, 'equity': 100.0, 'debt': 50.0, 'cash': 10.0, 'sharesOut': 10.0}
    quarter = {'assets': 500.0, 'liabilities': 250.0, 'equity': 250.0, 'debt': 60.0, 'cash': 20.0, 'sharesOut': 10.0}
    docs = {'universe.json': {'members': [{'symbol': 'X', 'sector': 'Industrials', 'name': 'X', 'industry': 'x'}]},
            'fundamentals.json': {'companies': {'X': {'currency': 'USD', 'info': {'marketCap': 1000e6, 'sharesOutstanding': 10e6},
                                                      'annual': {'2025-12-31': year}, 'quarterly': {'2026-09-30': quarter, '2026-06-30': {'equity': 90.0}}}}},
            'prices.json': {'companies': {'X': {'close': 100.0}}}}
    monkeypatch.setattr(sc, 'load', lambda name, *a, **k: docs[name])
    saved = {}
    monkeypatch.setattr(sc, 'save', lambda name, doc: saved.update(doc))
    sc.main()
    x = saved['companies']['X']
    assert (x['basis'], x['balance'], x['pb'], x['pe'], x['ev']) == ('FY 2025-12-31', '2026-09-30', 4.0, 100.0, 1040.0)
    assert (x['roe'], x['debtEquity']) == (0.1, 0.24)          # the year's own equity; debt and P/B from the newest sheet


def test_outside_capital_is_whole_and_never_negative():
    import listed_part as lp
    bal = {'assets': 61479.0, 'liabilities': 27866.0, 'equity': 20981.0}                               # FCX, 2026-09-30
    assert lp.outside_capital(bal) == 12632.0                                                          # Yahoo's minority interest
    assert lp.outside_capital({**bal, 'equity': 34000.0}) == 0 and lp.outside_capital({**bal, 'liabilities': None}) == 0
    assert lp.outside_capital({'assets': 92323.0, 'liabilities': 93339.0, 'equity': -3954.0}) == 2938.0   # MCK


def test_outside_claim_in_enterprise_value():
    import listed_part as lp
    bal = {'assets': 100.0, 'liabilities': 60.0, 'equity': 30.0}                                       # 10 of outside owners
    info = {'marketCap': 1060e6, 'currentPrice': 10.0}                                                  # 106 shares
    assert lp.outside_claim(info, bal, 100.0, None, False) == 10.0                                       # FCX: an issue, not units
    assert lp.outside_claim(info, bal, 105.4, None, True) == 4.0                                         # BXP: units of 6 are counted
    assert lp.outside_claim(info, bal, 100.0, None, True) == 0                                           # IBKR: all counted
    assert lp.outside_claim(info, bal, None, None, True) == 0 and lp.outside_claim({}, bal, 100.0, 9.0, True) == 0
    assert lp.outside_claim(info, bal, 106.0, None, False, {'mcap': 1053.0}) == 3.0                      # MWH: B shares in the count
    assert lp.outside_claim(info, {**bal, 'equity': 41.0}, 100.0, None, False) == 0                      # negative
    assert lp.outside_claim(info, {**bal, 'equity': None}, 100.0, None, False) == 0
    assert lp.outside_claim(info, {'assets': 50.0, 'liabilities': 60.0, 'equity': -13.0}, 100.0, None, False) == 3.0   # HCA
