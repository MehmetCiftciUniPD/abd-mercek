"""Point-in-time S&P 500 membership: additions, removals, renames, late removals."""
import membership as M

CURRENT = [{'symbol': 'AAA', 'added': '2000-01-01'}, {'symbol': 'NEW', 'added': '2024-09-23'},
           {'symbol': 'CPAY', 'added': '2009-06-24'}]
CHANGES = [
    {'date': '2024-09-23', 'added': 'NEW', 'removed': 'OLD', 'reason': 'Market capitalization change.'},
    {'date': '2024-03-25', 'added': 'CPAY', 'removed': 'FLT', 'reason': 'FLEETCOR changed its name to Corpay and ticker symbol from FLT to CPAY.'},
    {'date': '2023-03-15', 'added': 'REPL', 'removed': 'SIVB', 'reason': 'The FDIC placed SVB into receivership.'},
    {'date': '2025-06-01', 'added': None, 'removed': 'REPL', 'reason': 'Acquired.'},
    {'date': '2020-03-02', 'added': 'IR', 'removed': 'XEC', 'reason': 'Gardner Denver acquired a business then changed its name to Ingersoll Rand.'},
]
for c in CHANGES:
    c['rename'] = M.is_rename(c)
RECORD = {'changes': CHANGES, 'lateRemoved': [{'symbol': 'LATE', 'added': '2015-05-05'}]}


def test_rename_detection():
    assert CHANGES[1]['rename']                        # ticker change, same company
    assert not CHANGES[0]['rename'] and not CHANGES[2]['rename']
    assert not CHANGES[4]['rename']                    # a different company took the slot


def test_members_before_and_after_a_replacement():
    before = M.members_at('2024-09-20', RECORD, CURRENT)
    after = M.members_at('2024-09-24', RECORD, CURRENT)
    assert 'OLD' in before and 'NEW' not in before     # no look-ahead: NEW joined later
    assert 'NEW' in after and 'OLD' not in after


def test_failed_member_is_in_the_universe_until_removed():
    assert 'SIVB' in M.members_at('2023-03-01', RECORD, CURRENT)
    assert 'SIVB' not in M.members_at('2023-03-16', RECORD, CURRENT)
    # A name that joined and later left: member only in between.
    assert 'REPL' not in M.members_at('2023-03-01', RECORD, CURRENT)
    assert 'REPL' in M.members_at('2024-01-01', RECORD, CURRENT)
    assert 'REPL' not in M.members_at('2025-06-02', RECORD, CURRENT)


def test_rename_does_not_double_count():
    m = M.members_at('2023-01-01', RECORD, CURRENT)
    assert 'CPAY' in m and 'FLT' not in m


def test_late_removed_names_count_from_their_addition():
    assert 'LATE' in M.members_at('2020-01-01', RECORD, CURRENT)
    assert 'LATE' not in M.members_at('2015-01-01', RECORD, CURRENT)


def test_yahoo_symbol():
    assert M.yahoo('BRK.B') == 'BRK-B'
