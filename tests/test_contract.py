"""Shared data contract (contract.py): helper rules and the datasets that already carry it."""
import json
from pathlib import Path

import pytest

import contract

DATA = Path(__file__).resolve().parents[1] / 'data'
# Outputs whose producers write the contract keys.
FILES = {'bist': ['event-study', 'screens', 'quant', 'signal-lab', 'validation-report', 'data-confidence', 'health', 'price-anomalies', 'panel', 'market-latest', 'price-history', 'benchmarks',
                  'statement-registry', 'liquidity', 'splits', 'share-history', 'history', 'market-events', 'insider-trades', 'buybacks', 'macro-lp', 'tr-macro',
                  'broker-scorecard', 'daily-summary', 'foreign-flows', 'foreign-ratios', 'foreks-reports', 'fund-holdings',
                  'fund-transfers', 'kap-universe', 'live', 'scorecard', 'smc-summary', 'spk-actions', 'statement-updates', 'takas'],
         'abd': ['backtest', 'pairs', 'membership', 'health', 'confidence', 'prices', 'price-history', 'earnings', 'factors', 'fundamentals',
                 'macro', 'nasdaq-universe', 'options', 'extras', 'risk', 'returns', 'regime', 'scorecard', 'universe',
                 'nasdaq-prices', 'nasdaq-price-history', 'nasdaq-earnings', 'nasdaq-factors', 'nasdaq-fundamentals', 'nasdaq-risk',
                 'nasdaq-returns', 'nasdaq-scorecard', 'nasdaq-confidence', 'sector-macro', 'smc', 'nasdaq-smc']}


def good(**kw):
    base = dict(as_of='2026-11-27', sources=['KAP'], coverage={'companies': 10}, validation='passed',
                methodology='x@1', limitations=['a'])
    base.update(kw)
    return contract.envelope('BIST', **base)


def test_envelope_is_valid_and_complete():
    doc = good()
    assert contract.check(doc) == []
    assert set(contract.REQUIRED) <= set(doc)


@pytest.mark.parametrize('bad', [dict(validation='ok'), dict(methodology='x'), dict(sources=[]),
                                 dict(coverage={}), dict(as_of='27.11.2026'), dict(limitations=[1])])
def test_envelope_rejects_bad_values(bad):
    with pytest.raises(ValueError):
        good(**bad)


def test_check_reports_missing_keys():
    assert 'missing asOf' in contract.check({'schemaVersion': 1})


def test_kap_id():
    assert contract.kap_id('https://kap.org.tr/tr/sirket-bilgileri/ozet/1303-a1-capital-yatirim') == '1303'
    assert contract.kap_id(None) is None


RESEARCH = Path(__file__).resolve().parents[1] / 'research'
PRODUCERS = {'bist': ['event-study', 'screens', 'quant', 'signal-lab', 'validate-sources', 'health', 'price_checks', 'panel', 'prices', 'price-history',
                      'statement-registry', 'daily-prices', 'share-history', 'statement_store', 'market-events', 'insider-trades', 'buybacks', 'macro-lp', 'evds',
                      'broker-scorecard', 'daily-summary', 'foreign-flows', 'foreign-ratios', 'foreks-reports', 'fund-holdings',
                      'insiders', 'kap-universe', 'live', 'scorecard', 'smc', 'spk-bulletins', 'statement-update', 'takas'],
             'abd': ['backtest', 'pairs', 'membership', 'health', 'confidence', 'prices', 'earnings', 'factors', 'fundamentals', 'macro',
                     'nasdaq-universe', 'options', 'providers', 'risk', 'scorecard', 'universe', 'sector-macro', 'smc']}
REPO = 'bist' if (RESEARCH / 'statement-registry.py').exists() else 'abd'


@pytest.mark.parametrize('script', PRODUCERS[REPO])
def test_producers_write_the_contract(script):
    src = (RESEARCH / f'{script}.py').read_text()
    assert 'contract.envelope(' in src or 'contract.store_envelope(' in src or '**envelope(' in src or '= envelope(' in src   # ABD: common.envelope


@pytest.mark.parametrize('name', FILES[REPO])
def test_datasets_with_contract_keys_are_valid(name):
    """A file written by an older producer may not carry the keys yet; one that carries any must be valid."""
    path = DATA / f'{name}.json'
    if not path.exists():
        pytest.skip(f'{name}.json not present (data not pulled)')
    doc = json.loads(path.read_text())
    if not any(k in doc for k in ('methodologyVersion', 'validationStatus', 'limitations')):
        pytest.skip(f'{name}.json predates the contract; its producer adds it on the next run')
    assert contract.check(doc) == []


# Maps keyed by company code carry the contract in a sidecar <name>.meta.json.
SIDECARS = {'bist': ['ai-analyses', 'kap-summary-2026-09', 'kap-summary-gaps', 'broker-summary-2026-09', 'research-2026-09',
                     'history-gaps', 'price-history-gaps'], 'abd': ['ai-analyses']}
# Files whose own `sources` / `asOf` keys mean something else (read by the page) also use a sidecar.
CLASHING = {'bist': ['broker-calls', 'broker-reports', 'risk-flags'], 'abd': []}
SIDECAR_PRODUCERS = {'bist': ['ai-analyses', 'kap-summary', 'broker-summary', 'history', 'price-history', 'enrich',
                              'broker-calls', 'broker-reports'], 'abd': ['ai-analyses']}


@pytest.mark.parametrize('script', SIDECAR_PRODUCERS[REPO])
def test_map_producers_write_a_sidecar(script):
    assert 'contract.write_sidecar(' in (RESEARCH / f'{script}.py').read_text()


@pytest.mark.parametrize('name', SIDECARS[REPO])
def test_sidecars_are_valid_and_leave_the_map_unchanged(name):
    path = DATA / f'{name}.json'
    if not path.exists():
        pytest.skip(f'{name}.json not present (data not pulled)')
    assert contract.check(contract.meta(path)) == []
    doc = json.loads(path.read_text())
    assert not set(contract.REQUIRED) & set(doc)     # the map itself has only its own keys


@pytest.mark.parametrize('name', CLASHING[REPO])
def test_clashing_files_keep_their_keys_and_have_a_valid_sidecar(name):
    path = DATA / f'{name}.json'
    if not path.exists():
        pytest.skip(f'{name}.json not present (data not pulled)')
    assert contract.check(json.loads(contract.sidecar(path).read_text())) == []
    doc = json.loads(path.read_text())
    assert 'methodologyVersion' not in doc and 'validationStatus' not in doc   # the page reads its own sources / asOf


def test_write_sidecar_and_meta(tmp_path):
    path = tmp_path / 'x.json'
    path.write_text(json.dumps({'AAA': 1}))
    contract.write_sidecar(path, good())
    assert contract.sidecar(path).name == 'x.meta.json'
    assert contract.check(contract.meta(path)) == [] and json.loads(path.read_text()) == {'AAA': 1}
    inline = tmp_path / 'y.json'
    inline.write_text(json.dumps({**good(), 'rows': []}))
    assert contract.meta(inline)['methodologyVersion'] == 'x@1'
    assert contract.meta(tmp_path / 'none.json') is None
    with pytest.raises(ValueError):
        contract.write_sidecar(path, {'schemaVersion': 1})


def test_store_envelope_dates_the_newest_record():
    m = contract.store_envelope('BIST', [{'d': '2026-11-02T10:00'}, {'d': '2026-11-30T18:30'}, {'x': 1}], 'd',
                                sources=['KAP'], methodology='x@1')
    assert contract.check(m) == [] and m['asOf'] == '2026-11-30' and m['coverage'] == {'records': 2}
