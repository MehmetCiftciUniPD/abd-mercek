"""Companies with two listed share classes count once, and a wrong share count at one class is corrected."""
import share_classes as sc
from scorecard import older_basis

MEMBERS = [dict(symbol='FOXA', cik='1'), dict(symbol='FOX', cik='1'), dict(symbol='KO', cik='2'), dict(symbol='Z'), dict(symbol='ZG'), dict(symbol='X')]
FUND = {'FOXA': {'info': {'marketCap': 41332e6}}, 'FOX': {'info': {'marketCap': 27434e6}}, 'KO': {'info': {'marketCap': 3e11}},
        'Z': {'info': {'longName': 'Zillow Group, Inc.', 'marketCap': 10e9}}, 'ZG': {'info': {'longName': 'Zillow Group, Inc.', 'marketCap': 10e9}}}
PRICES = {'FOXA': dict(close=73.84, adv=429e6), 'FOX': dict(close=65.85, adv=62e6), 'KO': dict(close=70, adv=1e9), 'Z': dict(close=44, adv=121e6), 'ZG': dict(close=44, adv=31e6)}


def test_the_most_traded_class_stands_for_the_company():
    assert sc.secondary(MEMBERS, FUND, PRICES) == {'FOX': 'FOXA', 'ZG': 'Z'}


def test_only_the_class_that_disagrees_with_both_counts_is_corrected():
    g = ['FOXA', 'FOX']
    assert sc.class_cap('FOXA', g, FUND, PRICES, 428.0) == round(428 * 73.84, 1)
    assert sc.class_cap('FOX', g, FUND, PRICES, 428.0) is None
    assert sc.class_cap('FOXA', g, FUND, PRICES, 560.0) is None        # the statements agree with it
    assert sc.class_cap('FOXA', g, FUND, PRICES, None) is None
    assert sc.class_cap('KO', [], FUND, PRICES, 1.0) is None           # one class: nothing to compare with
    assert older_basis({'classCount': True}, '2026-12-29T04:00:00+00:00')


def test_a_preference_share_is_no_company():
    import importlib
    assert importlib.import_module('nasdaq-universe').other_security('Liberty Latin America Ltd. - Series A Preference Shares')
