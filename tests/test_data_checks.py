"""Checks shown on the company file: how many pass and which do not."""
import pytest

import data_checks


@pytest.fixture
def dc():
    return data_checks


CORE = dict.fromkeys(('revenue', 'netIncome', 'assets', 'liabilities', 'equity', 'cash', 'ocf', 'sharesOut'), 1.0)
Q = {q: CORE for q in ('2025-09-30', '2025-12-31', '2026-03-31', '2026-06-30', '2026-09-30')}
PRICE = {'close': 10.0, 'date': '2026-12-29'}


def run(dc, card=None, price=PRICE, **more):
    keys = {k: more.pop(k) for k in ('kept', 'flagged') if k in more}
    return dc.checks({'annual': {'2025-12-31': CORE}, 'quarterly': Q, **more}, card, price, '2026-12-29', **keys)


def test_all_pass(dc):
    assert run(dc) == {'ok': 7, 'n': 7, 'r': []}
    assert dc.checks({}, {}, PRICE, '2026-12-29') is None


def test_outside_owners_and_share_classes_are_not_faults(dc):
    """Assets above liabilities + equity are the outside owners' part, a cap above price x shares a second class."""
    assert run(dc, annual={'2025-12-31': dict(CORE, assets=100.0)}, info={'marketCap': 900, 'sharesOutstanding': 10})['ok'] == 7


def test_known_problems(dc):
    assert run(dc, {'newerQuarter': {'netIncome': 1}})['r'] == ['açıklanan son çeyrek Yahoo tablolarında henüz yok']
    assert run(dc, price={'close': 10.0, 'date': '2026-12-28'})['r'] == ['son seansın kapanışı yok']
    assert '08.03.2021' in run(dc, flagged={'cut': True, 'since': '2021-03-08'})['r'][0]
    assert run(dc, flagged={'cut': False})['ok'] == 7
    assert run(dc, {'fcfUnclear': True, 'soldCashInside': True})['ok'] == 6


def test_only_the_last_four_quarters_count(dc):
    assert run(dc, derivedQuarter={'2025-09-30': {}})['ok'] == 7
    assert run(dc, derivedQuarter={'2026-06-30': {}})['ok'] == 6
    assert run(dc, commonFixed={'quarterly': ['2025-09-30']})['ok'] == 7
    assert run(dc, sheetFixed={'quarterly': {'2026-09-30': ['debt']}}, card={'debtUnknown': True})['r'] == ['son bilançoda borç eksik']


def test_quarters_that_do_not_add_up_and_rows_that_contradict(dc):
    assert run(dc, {'basis': 'FY 2025-12-31'})['r'] == ['son dört çeyrek toplanamadı, oranlar son mali yıldan']
    assert run(dc, {'basis': 'FY 2026-09-30'})['ok'] == 7   # the year has just ended
    q = dict(Q, **{'2026-06-30': dict(CORE, netIncome=-5.0, eps=0.4)})
    assert run(dc, quarterly=q)['r'] == ['Yahoo’nun hisse başı kârı net kârıyla çelişiyor, gösterilmiyor']
    q = dict(Q, **{'2026-09-30': dict(CORE, assets=None)})
    assert run(dc, quarterly=q)['r'] == ['son çeyrek tablosunda 1 temel kalem eksik']
