"""The reported quarter that Yahoo's tables do not hold yet (KR, December 2026)."""
from datetime import datetime, timezone

import newer_quarter as n
import oneoff

M = 1e6
KR = {'2025-10-31': -1320.0, '2026-01-31': 854.0, '2026-04-30': 903.0, '2026-07-31': 641.0}


def stamp(day):
    return datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp()


def raw(trailing=3049.0, eps=1.11, end='2026-10-31'):
    return {'info': {'netIncomeToCommon': trailing * M, 'mostRecentQuarter': stamp('2026-11-07')},
            'quarterly': {end: {n.EPS: eps, n.SHARES: 591 * M, n.REVENUE: 34874 * M}}}


QUARTERS = {p: {'netIncome': v} for p, v in KR.items()}


def test_the_new_quarter_is_the_trailing_profit_less_three():
    assert n.find(raw(), QUARTERS) == {'end': '2026-10-31', 'netIncome': 651.0, 'revenue': 34874.0, 'ttmNetIncome': 3049.0}


def test_unconfirmed_profit_is_only_announced():
    assert n.find(raw(eps=0.4), QUARTERS) == {'end': '2026-11-07'}
    assert n.find(raw(end='2026-07-31'), QUARTERS) == {'end': '2026-11-07'}


def test_nothing_newer():
    r = raw(end='2026-07-31')
    r['info']['mostRecentQuarter'] = stamp('2026-07-31')
    assert n.find(r, QUARTERS) is None and n.find({'info': {}, 'quarterly': {}}, {}) is None


def test_quarters_apart_are_not_added_up():
    assert n.find(raw(), {p: v for p, v in QUARTERS.items() if p != '2026-04-30'}) == {'end': '2026-11-07'}


def test_one_offs_of_the_year_in_the_pe():
    rec = {'quarterly': QUARTERS, 'oneoff': {'quarterly': {p: [v if v > 0 else 700.0, None] for p, v in KR.items()}}}
    newer = n.find(raw(), QUARTERS)
    assert oneoff.signs(rec, 1078.0, {}) and not oneoff.signs(oneoff.with_quarter(rec, newer), 3049.0, {})


def test_a_column_with_only_eps_takes_no_place_among_the_last_four():
    r = raw()
    r['quarterly'].update({p: {oneoff.NORMAL: 1 * M, 'Net Income': 1 * M} for p in KR})
    assert len(oneoff.periods(r)['quarterly']) == 3                                    # as it was
    assert len(oneoff.periods(n.without(r, QUARTERS))['quarterly']) == 4
