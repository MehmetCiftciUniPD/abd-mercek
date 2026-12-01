"""Run summary for GitHub Actions: collection, recording, validation and publication kept apart.

A green Pages deployment does not mean the data is right, and a red run does not say which part
failed. This prints a Markdown table for $GITHUB_STEP_SUMMARY:
  collection   from data/health.json: successful (every source fresh), partial, or failed (more
               than a quarter of the sources late or empty), with the failing sources named
  recording    outcome of the step that commits/pushes the data (BIST) or the data branch (ABD)
  validation   outcome of the pre-publication tests (unit, contract, smoke test)
  publication  outcome of publish-site.sh (the publish guard refuses an incomplete build)
Step outcomes come from the environment (COMMIT, TESTS, PUBLISH: success / failure / skipped /
cancelled / empty). Always exits 0: it reports, it does not decide.
Shared by bist-mercek and abd-mercek (identical file).
"""
import json
import os
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data'
WORDS = {'success': '✓ başarılı', 'failure': '✗ başarısız', 'skipped': '– atlandı', 'cancelled': '– iptal', '': '– çalışmadı'}


def checks_from(doc):
    """[(label, ok)] from either health format: BIST {'ok': bool}, ABD {'status': 'ok'|'uyarı'|'hata'|...}."""
    out = []
    for c in (doc or {}).get('checks', []):
        label = c.get('label') or c.get('name') or '?'
        if 'ok' in c and isinstance(c['ok'], bool):
            ok = c['ok']
        else:
            ok = c.get('status') in ('ok', 'doğrulanmadı', 'yapılandırma gerekli')   # not run is not a collection failure
        out.append((label, ok))
    return out


def collection(checks):
    if not checks:
        return 'bilinmiyor (sağlık dosyası yok)', []
    bad = [label for label, ok in checks if not ok]
    if not bad:
        return f'✓ başarılı ({len(checks)}/{len(checks)} kaynak)', bad
    word = '✗ başarısız' if len(bad) > len(checks) / 4 else '◐ kısmi'
    return f'{word} ({len(checks) - len(bad)}/{len(checks)} kaynak)', bad


def render(health, env):
    state, bad = collection(checks_from(health))
    rows = [('Toplama', state), ('Kayıt', WORDS.get(env.get('COMMIT', ''), env.get('COMMIT'))),
            ('Doğrulama (testler)', WORDS.get(env.get('TESTS', ''), env.get('TESTS'))),
            ('Yayın', WORDS.get(env.get('PUBLISH', ''), env.get('PUBLISH')))]
    lines = ['### Çalışma özeti', '', '| Aşama | Durum |', '|---|---|'] + [f'| {a} | {b} |' for a, b in rows]
    if bad:
        lines += ['', 'Geciken ya da boş kaynaklar: ' + ', '.join(bad[:12]) + (' …' if len(bad) > 12 else '')]
    if env.get('TESTS') == 'failure':
        lines += ['', 'Testler geçmediği için site yayımlanmadı; canlı site son sağlam sürümde.']
    elif env.get('PUBLISH') == 'failure':
        lines += ['', 'Yayın başarısız: yayın korumasının (publish_guard) ya da push hatasının ayrıntısı adım kaydında. Canlı site son sağlam sürümde.']
    return '\n'.join(lines) + '\n'


def main():
    path = DATA / 'health.json'
    health = json.loads(path.read_text()) if path.exists() else None
    sys.stdout.write(render(health, os.environ))
    return 0


if __name__ == '__main__':
    sys.exit(main())
