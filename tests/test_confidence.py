"""ABD data-confidence score: components, reasons, no filling-in."""
from datetime import date

import confidence as cf

TODAY = date(2026, 12, 1)
FULL = {'revenue': 1, 'netIncome': 1, 'assets': 100.0, 'liabilities': 60.0, 'equity': 40.0, 'cash': 1, 'ocf': 1, 'sharesOut': 1}


def company(**kw):
    c = {'annual': {'2025-12-31': dict(FULL)}, 'quarterly': {'2026-09-30': {}},
         'info': {'marketCap': 1000.0, 'sharesOutstanding': 10.0, 'currency': 'USD'}}
    c.update(kw)
    return c


def test_clean_company_scores_88_without_a_second_source():
    r = cf.score(company(), {'date': '2026-11-27', 'close': 100.0}, TODAY)
    assert r['parts'] == {'completeness': 1.0, 'freshness': 1.0, 'crossSource': 0.6, 'accounting': 1.0}
    assert r['score'] == 88 and any('SEC' in x for x in r['reasons'])


def test_missing_and_stale_inputs_lower_the_score_and_say_why():
    a = dict(FULL); a.pop('ocf'); a['liabilities'] = 50.0                   # 10% identity gap, one item missing
    r = cf.score(company(annual={'2025-12-31': a}, quarterly={'2026-03-31': {}}), {'date': '2026-11-01', 'close': 100.0}, TODAY)
    assert r['parts']['completeness'] == 7 / 8
    assert r['parts']['freshness'] == 0.2 * 0.5                              # 245-day-old quarter, 30-day-old price
    assert r['parts']['accounting'] == (0.7 + 1.0) / 2
    assert len(r['reasons']) >= 4


def test_multi_class_market_cap_gap_is_uncertain_not_wrong():
    r = cf.score(company(), {'date': '2026-11-27', 'close': 130.0}, TODAY)     # 30% above Yahoo's market cap
    assert r['parts']['accounting'] == (1.0 + 0.5) / 2


def test_nothing_to_check():
    r = cf.score({}, None, TODAY)
    assert r['parts']['completeness'] == 0 and r['parts']['freshness'] == 0 and r['parts']['accounting'] == 0.5
