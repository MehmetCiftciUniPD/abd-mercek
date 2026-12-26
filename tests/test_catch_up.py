"""catch-up.sh: a release during a scheduled run (offline, real git repositories, stand-in calculation scripts)."""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ('fundamentals', 'risk', 'sector-macro', 'backtest', 'pairs', 'earnings', 'scorecard', 'confidence')
STAND_IN = '''import os, sys
from pathlib import Path
{body}
with open('data/log', 'a') as f:
    f.write(f"{{os.environ.get('MERCEK_UNIVERSE', 'sp500')}} {{Path(sys.argv[0]).stem}} {version}\\n")
'''


def git(cwd, *args):
    return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repos(tmp_path):
    """(the release's clone, the run's shallow clone) of one repository."""
    dev = tmp_path / 'dev'
    (dev / 'research').mkdir(parents=True)
    (dev / '.gitignore').write_text('data/\n')
    (dev / 'page.html').write_text('1')
    for name in ('catch-up.sh', 'data-branch.sh'):
        (dev / 'research' / name).write_text((ROOT / 'research' / name).read_text())
    for s in SCRIPTS:
        (dev / 'research' / f'{s}.py').write_text(STAND_IN.format(body='', version='old'))
    git(tmp_path, 'init', '-q', '--bare', '-b', 'main', 'origin.git')
    git(dev, 'init', '-q', '-b', 'main')
    git(dev, 'remote', 'add', 'origin', (tmp_path / 'origin.git').as_uri())
    git(dev, 'add', '-A')
    git(dev, 'commit', '-qm', 'first')
    git(dev, 'push', '-q', 'origin', 'main')
    git(tmp_path, 'clone', '-q', '--depth', '1', (tmp_path / 'origin.git').as_uri(), 'run')
    (tmp_path / 'run' / 'data').mkdir()
    (tmp_path / 'run' / 'data' / 'nasdaq-universe.json').write_text('{}')
    return dev, tmp_path / 'run'


def release(dev, *changed, body=''):
    for path in changed:
        (dev / path).write_text(STAND_IN.format(body=body, version='new') if path.endswith('.py') else 'new')
    git(dev, 'commit', '-qam', 'release')
    git(dev, 'push', '-q', 'origin', 'main')


def catch_up(run, *args):
    env = {k: v for k, v in os.environ.items() if k not in ('MERCEK_UNIVERSE', 'GITHUB_ACTIONS')}
    out = subprocess.run(['bash', 'research/catch-up.sh', *args], cwd=run, env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    log = run / 'data' / 'log'
    return out.stdout, log.read_text().splitlines() if log.exists() else []


def store(clone):
    subprocess.run(['bash', 'research/data-branch.sh', 'push'], cwd=clone, check=True, capture_output=True)


def test_nothing_is_redone_without_a_changed_calculation(repos):
    dev, run = repos
    assert catch_up(run)[1] == []
    release(dev, 'page.html')
    out, log = catch_up(run)
    assert log == [] and 'no calculation changed' in out and (run / 'page.html').read_text() == 'new'


def test_a_release_during_the_run_redoes_the_scores_with_its_code(repos):
    dev, run = repos
    store(run)
    release(dev, 'research/scorecard.py')
    out, log = catch_up(run, '--push')
    assert 'sp500 scorecard new' in log and 'nasdaq scorecard new' in log
    assert log.index('sp500 fundamentals old') < log.index('sp500 scorecard new') < log.index('nasdaq fundamentals old')
    git(run, 'fetch', '-q', 'origin', 'data')
    assert 'sp500 scorecard new' in git(run, 'show', 'FETCH_HEAD:data/log')
    assert catch_up(run)[1] == log                       # caught up: the second call does nothing


def test_data_a_release_stored_meanwhile_is_used_not_replaced(repos):
    dev, run = repos
    store(run)                                           # the run's own push, then its tests start
    release(dev, 'research/scorecard.py')
    (dev / 'data').mkdir()
    (dev / 'data' / 'log').write_text('downloaded by the release\n')
    store(dev)
    out, log = catch_up(run, '--push')
    assert log == ['downloaded by the release'] and 'using its data' in out
    git(run, 'fetch', '-q', 'origin', 'data')
    assert git(run, 'show', 'FETCH_HEAD:data/log') == 'downloaded by the release\n'


def test_a_failing_script_stops_neither_the_others_nor_the_run(repos):
    dev, run = repos
    release(dev, 'research/risk.py', body='raise SystemExit(1)')
    out, log = catch_up(run)
    assert '::warning::catch-up: risk.py (sp500) failed' in out and 'sp500 scorecard old' in log and 'nasdaq confidence old' in log


def test_a_main_that_does_not_follow_is_left_alone(repos):
    dev, run = repos
    git(run, 'commit', '-q', '--allow-empty', '-m', 'own')
    release(dev, 'research/scorecard.py')
    out, log = catch_up(run)
    assert 'cannot be fast-forwarded' in out and log == []


def test_the_workflow_catches_up_before_it_stores_and_publishes():
    text = (ROOT / '.github' / 'workflows' / 'update.yml').read_text()
    first, second = text.index('catch-up.sh\n'), text.index('catch-up.sh --push')
    assert text.index('ai-analyses.py --limit') < first < text.index('data-branch.sh push') < second < text.index('publish-site.sh')
    listed = (ROOT / 'research' / 'catch-up.sh').read_text()
    assert all(s in listed and (ROOT / 'research' / f'{s}.py').exists() for s in SCRIPTS)
