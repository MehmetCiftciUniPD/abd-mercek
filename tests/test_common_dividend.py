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
