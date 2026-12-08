"""run_plan.py: which duties a scheduled run takes (GitHub fires triggers late or not at all)."""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'research'))
import run_plan as rp  # noqa: E402


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def test_last_slot_skips_the_weekend():
    assert rp.last_slot(at('2026-12-08T19:00:00'), *rp.SLOTS['close']) == at('2026-12-07T22:17:00')
    assert rp.last_slot(at('2026-12-06T12:00:00'), *rp.SLOTS['close']) == at('2026-12-04T22:17:00')   # Sunday
    assert rp.last_slot(at('2026-12-08T19:00:00'), *rp.SLOTS['saturday']) == at('2026-12-05T06:41:00')


def test_due_after_the_slot_and_once(tmp_path):
    (tmp_path / 'prices.json').write_text(json.dumps({'generatedAt': '2026-12-08T10:46+03:00'}))
    (tmp_path / 'nasdaq-universe.json').write_text(json.dumps({'generatedAt': '2026-12-05T18:59+03:00'}))
    assert rp.plan('schedule', at('2026-12-08T19:00:00'), tmp_path) == []               # Monday's slot was run at 07:46
    assert rp.plan('schedule', at('2026-12-08T23:30:00'), tmp_path) == ['close']        # Tuesday's slot has passed
    rp.mark(['close'], at('2026-12-09T03:00:00'), tmp_path)                             # taken by a late trigger
    assert rp.plan('schedule', at('2026-12-09T09:00:00'), tmp_path) == []
    assert rp.plan('schedule', at('2026-12-12T07:00:00'), tmp_path) == ['close', 'saturday']   # Friday's slot missed too
    assert rp.plan('workflow_dispatch', at('2026-12-09T09:00:00'), tmp_path) == sorted(rp.SLOTS)
    doc = json.loads((tmp_path / rp.FILE).read_text())
    assert doc['market'] == 'US' and doc['lastRun'] == {'close': '2026-12-09T03:00:00+00:00'}


def test_nothing_known_means_due(tmp_path):
    assert rp.plan('schedule', at('2026-12-08T15:00:00'), tmp_path) == sorted(rp.SLOTS)


def test_slots_match_the_workflow_triggers():
    text = (ROOT / '.github' / 'workflows' / 'update.yml').read_text()
    crons = set(re.findall(r"cron: '([^']+)'", text))
    for hour, minute, days in rp.SLOTS.values():
        dow = '1-5' if list(days) == list(range(5)) else '6'
        assert f'{minute} {hour} * * {dow}' in crons
    assert 'needs.plan.outputs.saturday' in text and 'github.event.schedule' not in text


def test_a_mark_saved_at_the_start_counts_before_the_data_branch_has_it(tmp_path):
    (tmp_path / 'prices.json').write_text(json.dumps({'generatedAt': '2026-12-08T10:46+03:00'}))
    early = tmp_path / 'cache.json'
    early.write_text(json.dumps({'lastRun': {'close': '2026-12-08T23:00:00+00:00'}}))   # the run died before its push
    now = at('2026-12-09T01:30:00')
    assert rp.plan('schedule', now, tmp_path) == ['close', 'saturday']
    assert rp.plan('schedule', now, tmp_path, [early]) == ['saturday']
    assert rp.plan('schedule', now, tmp_path, [tmp_path / 'missing.json']) == ['close', 'saturday']


def test_weekly_batches_only_on_a_scheduled_saturday_duty(tmp_path, capsys):
    rp.main(['plan', '--event', 'workflow_dispatch', '--data', str(tmp_path)])
    out = capsys.readouterr().out
    assert 'saturday=true' in out and 'weekly=false' in out
    rp.main(['plan', '--event', 'schedule', '--data', str(tmp_path), '--now', '2026-12-12T07:00:00+00:00'])
    assert 'weekly=true' in capsys.readouterr().out
