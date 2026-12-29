"""The dividend yield is the common holders' (scorecard.pays_common)."""
import scorecard as sc


def test_last_ex_dividend_day_decides():
    paid = lambda day: sc.pays_common({'exDividendDate': day}, '2026-12-28')
    assert paid('2026-11-12') and paid('2027-01-15') and paid('2025-12-26')
    assert not paid('2025-09-02') and not paid('2009-12-29')      # TDG, ATLC
    assert not paid(None)                                          # MSTR, BHF, YSWY: only others were paid


def test_preferred_dividends_in_the_cash_row():
    assert sc.common_rate(0.032, 2.13, 8287.0) == 2.13 / 100      # OXY
    assert sc.common_rate(0.0254, 0.53, 0) is None                 # WRB: a special dividend, no preferred shares
    assert sc.common_rate(0.0237, 2.2, 0.2) is None                # close enough
    assert sc.common_rate(0.03, 0, 100.0) is None and sc.common_rate(None, 2.0, 100.0) is None


def test_yield_of_a_share_over_the_last_year():
    import pandas as pd
    import prices as pr
    at = lambda *xs: pd.Series({pd.Timestamp(d): v for d, v in xs})
    today = pd.Timestamp('2026-12-28')
    # The same payment a year apart is counted once (five in 366 days).
    assert pr.paid_per_share(at(('2025-12-29', 1.0), ('2026-03-27', 1.0), ('2026-06-26', 1.0), ('2026-09-25', 1.0), ('2026-12-24', 1.0)), today) == 4.0
    # The December payment fell two days outside the calendar year (MO): still four.
    assert pr.paid_per_share(at(('2025-12-26', 1.06), ('2026-03-25', 1.06), ('2026-06-15', 1.06), ('2026-09-15', 1.11)), today) == 4.29
    assert pr.paid_per_share(at(('2025-09-01', 1.0)), today) == 0.0
    assert pr.paid_per_share(at(('2026-06-01', 0.0)), today) == 0.0


def test_a_special_dividend_is_said():
    assert sc.special_part(0.034, 0.56) == 0.56 / 100        # COST
    assert sc.special_part(0.0181, 0) == 0                    # SWKS stopped paying
    assert sc.special_part(0.0204, 2.13) is None and sc.special_part(None, 2.0) is None


def test_the_range_is_of_traded_closes():
    import pandas as pd
    import prices as pr
    days = pd.bdate_range('2026-01-05', periods=40)
    traded = pd.Series(100.0, index=days)
    adjusted = traded.copy(); adjusted.iloc[:20] = 90.0      # a 10% dividend
    assert pr.price_range(traded, adjusted) == (100.0, 100.0)
    adjusted.iloc[:5] = float('nan')                          # cut by the price check
    traded.iloc[2] = 500.0
    assert pr.price_range(traded, adjusted) == (100.0, 100.0)


def test_a_listing_starts_at_its_first_trade():
    import pandas as pd
    import prices as pr
    days = pd.bdate_range('2026-06-26', periods=4)
    close = pd.DataFrame({'MFP': [110.5, 35.0, 40.0, 39.0], '^VIX': [15.0, 16.0, 15.0, 14.0]}, index=days)
    volume = pd.DataFrame({'MFP': [0, 82100, 0, 500], '^VIX': [0, 0, 0, 0]}, index=days)
    got = pr.traded_start(close, volume, ['MFP'])
    assert got['MFP'].isna().tolist() == [True, False, False, False]      # a quiet later session stays
    assert got['^VIX'].equals(close['^VIX']) and close['MFP'].notna().all()
