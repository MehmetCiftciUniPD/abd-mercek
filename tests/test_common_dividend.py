"""The dividend yield is the common holders' (scorecard.pays_common)."""
import scorecard as sc


def test_last_ex_dividend_day_decides():
    paid = lambda day: sc.pays_common({'exDividendDate': day}, '2026-12-28')
    assert paid('2026-11-12') and paid('2027-01-15') and paid('2025-12-26')
    assert not paid('2025-09-02') and not paid('2009-12-29')      # TDG, ATLC
    assert not paid(None)                                          # MSTR, BHF, YSWY: only others were paid
