"""Publish guard: a clearly smaller build must not replace the live site."""
import json

import publish_guard as g


def build(tmp, name, companies, prices):
    root = tmp / name
    (root / 'prices').mkdir(parents=True)
    (root / 'data.json').write_text(json.dumps({'meta': {}, 'companies': {str(i): {} for i in range(companies)}}))
    for i in range(prices):
        (root / 'prices' / f'{i}.json').write_text('{}')
    return root


def test_same_size_publishes(tmp_path):
    old, new = build(tmp_path, 'old', 600, 600), build(tmp_path, 'new', 598, 590)
    assert g.compare(g.measure(new), g.measure(old)) == []
    assert g.main(['x', str(new), str(old)]) == 0


def test_partial_collection_is_refused(tmp_path, monkeypatch):
    old = build(tmp_path, 'old', 600, 600)
    assert g.main(['x', str(build(tmp_path, 'rows', 500, 600)), str(old)]) == 1     # 17% fewer companies
    assert g.main(['x', str(build(tmp_path, 'files', 600, 400)), str(old)]) == 1    # a third of price files gone
    monkeypatch.setenv('MERCEK_ALLOW_SHRINK', '1')
    assert g.main(['x', str(build(tmp_path, 'files2', 600, 400)), str(old)]) == 0  # intentional


def test_abd_rows_key_and_missing_directory(tmp_path):
    root = tmp_path / 'abd'
    root.mkdir()
    (root / 'data.json').write_text(json.dumps({'rows': [1, 2, 3]}))
    assert g.measure(root) == {'data.json:rows': 3}
    assert g.compare({}, {'co/': 100}) == ['co/ 100 -> 0']                          # directory vanished


def test_nothing_published_yet(tmp_path):
    assert g.main(['x', str(build(tmp_path, 'new', 10, 10)), str(tmp_path / 'none')]) == 0
