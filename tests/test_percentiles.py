"""Percentiles compare a ratio only with the same ratio."""
import scorecard as sc


def test_second_measure_is_ranked_among_itself():
    first = {'A': 0.02, 'B': 0.04, 'C': 0.06, 'BANK': None, 'LOSS': None, 'NONE': None}
    second = {'A': 0.01, 'B': 0.02, 'C': 0.03, 'BANK': 0.025, 'LOSS': -0.5, 'NONE': None}
    got = sc.pct_first(first, second)
    assert (got['A'], got['B'], got['C']) == (0, 50, 100)     # as if the others were not there
    assert got['BANK'] == 75                                  # above A, B and the loss, below C
    assert got['LOSS'] == 0 and 'NONE' not in got


def test_equal_values_share_one_rank_whatever_the_order():
    values = {'A': 5, 'B': 6, 'C': 6, 'D': 6, 'E': 9}
    got = sc.pct_ranks(values)
    assert got == {'A': 0, 'B': 50, 'C': 50, 'D': 50, 'E': 100}
    assert sc.pct_ranks(dict(reversed(values.items()))) == got
    assert sc.pct_ranks(values, higher_better=False) == {'A': 100, 'B': 50, 'C': 50, 'D': 50, 'E': 0}
    assert sc.pct_ranks({'A': 1}) == {'A': 50}
    assert sc.pct_ranks({'A': 1, 'B': 2, 'C': 3, 'D': 4}, digits=2)['B'] == 33.33
