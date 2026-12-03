import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'research'))
import vintages as v  # noqa: E402


def co(fetched, annual):
    return {'fetched': fetched + 'T10:00:00+00:00', 'annual': annual}


def test_versions_are_appended_never_rewritten():
    store = {}
    assert v.record(store, {'A': co('2026-01-10', {'2025-12-31': {'revenue': 100.0, 'netIncome': None}})})['new'] == 1
    # same figures again: nothing new
    assert v.record(store, {'A': co('2026-01-20', {'2025-12-31': {'revenue': 100.0}})}) == {'new': 0, 'revised': 0, 'filled': 0}
    # a missing figure appears, then a restatement, then the figure goes missing (not a version)
    assert v.record(store, {'A': co('2026-02-01', {'2025-12-31': {'revenue': 100.0, 'netIncome': 9.0}})})['filled'] == 1
    assert v.record(store, {'A': co('2026-03-01', {'2025-12-31': {'revenue': 95.0, 'netIncome': 9.0}})})['revised'] == 1
    assert v.record(store, {'A': co('2026-04-01', {'2025-12-31': {'revenue': None, 'netIncome': 9.0}})}) == {'new': 0, 'revised': 0, 'filled': 0}
    versions = store['A']['annual']['2025-12-31']
    assert [x['kind'] for x in versions] == ['new', 'filled', 'revised']
    assert versions[0]['values'] == {'revenue': 100.0}             # the first version is untouched
    assert versions[2]['changed'] == {'revenue': [100.0, 95.0]}
    assert v.as_of(store, 'A', 'annual', '2026-01-31', '2026-01-31') is None
    assert v.as_of(store, 'A', 'annual', '2025-12-31', '2026-01-09') is None
    assert v.as_of(store, 'A', 'annual', '2025-12-31', '2026-01-15') == {'revenue': 100.0}
    assert v.as_of(store, 'A', 'annual', '2025-12-31', '2026-02-15') == {'revenue': 100.0, 'netIncome': 9.0}
    assert v.as_of(store, 'A', 'annual', '2025-12-31', '2026-12-01') == {'revenue': 95.0, 'netIncome': 9.0}


def test_dropped_periods_stay_and_old_retrievals_do_not_rewrite():
    store = {}
    v.record(store, {'A': co('2026-01-10', {'2021-12-31': {'revenue': 50.0}, '2025-12-31': {'revenue': 100.0}})})
    v.record(store, {'A': co('2026-06-10', {'2025-12-31': {'revenue': 100.0}})})     # Yahoo dropped 2021
    assert '2021-12-31' in store['A']['annual']
    assert v.record(store, {'A': co('2026-05-01', {'2025-12-31': {'revenue': 80.0}})})['revised'] == 0   # older than the latest
    assert len(store['A']['annual']['2025-12-31']) == 1


def test_tiny_float_noise_is_not_a_revision():
    store = {}
    v.record(store, {'A': co('2026-01-10', {'2025-12-31': {'eps': 4.57}})})
    assert v.record(store, {'A': co('2026-02-10', {'2025-12-31': {'eps': 4.57 + 1e-13}})})['revised'] == 0


def test_small_real_change_is_a_revision():
    store = {}
    v.record(store, {'A': co('2026-01-10', {'2025-12-31': {'revenue': 391035.0}})})
    assert v.record(store, {'A': co('2026-02-10', {'2025-12-31': {'revenue': 391035.3}})})['revised'] == 1


def test_lost_store_is_not_restarted(tmp_path, monkeypatch):
    import json
    import pytest
    monkeypatch.setattr(v, 'load', lambda name: json.loads((tmp_path / name).read_text()) if (tmp_path / name).exists() else None)
    assert v.load_store(None) == ({}, None)                     # first run: a new store is fine
    with pytest.raises(v.LostStore):
        v.load_store('2026-12-03')                              # the previous run had one: lost
    (tmp_path / v.FILE).write_text(json.dumps({'started': '2026-12-10', 'companies': {}}))
    with pytest.raises(v.LostStore):
        v.load_store('2026-12-03')                              # a younger store replaced the old one
    (tmp_path / v.FILE).write_text(json.dumps({'started': '2026-12-03', 'companies': {'A': {}}}))
    assert v.load_store('2026-12-03') == ({'A': {}}, '2026-12-03')
