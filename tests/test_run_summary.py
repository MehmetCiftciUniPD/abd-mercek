"""Run summary: collection, recording, validation and publication reported separately."""
import run_summary as rs


def test_bist_and_abd_health_formats():
    bist = {'checks': [{'label': 'A', 'ok': True}, {'label': 'B', 'ok': False}]}
    abd = {'checks': [{'name': 'X', 'status': 'ok'}, {'name': 'Y', 'status': 'hata'}, {'name': 'Z', 'status': 'doğrulanmadı'}]}
    assert rs.checks_from(bist) == [('A', True), ('B', False)]
    assert rs.checks_from(abd) == [('X', True), ('Y', False), ('Z', True)]   # not configured is not a failure


def test_collection_states():
    assert rs.collection([('a', True)] * 4)[0].startswith('✓')
    assert rs.collection([('a', True)] * 7 + [('b', False)])[0].startswith('◐')
    assert rs.collection([('a', True)] * 2 + [('b', False)] * 2)[0].startswith('✗')
    assert rs.collection([])[0].startswith('bilinmiyor')


def test_render_explains_why_nothing_was_published():
    out = rs.render({'checks': [{'label': 'Fiyat', 'ok': False}, {'label': 'B', 'ok': True}]},
                    {'COMMIT': 'success', 'TESTS': 'failure', 'PUBLISH': 'skipped'})
    assert '| Doğrulama (testler) | ✗ başarısız |' in out and '| Yayın | – atlandı |' in out
    assert 'Fiyat' in out and 'son sağlam sürümde' in out
    out = rs.render(None, {'TESTS': 'success', 'PUBLISH': 'failure'})
    assert 'publish_guard' in out and 'bilinmiyor' in out
