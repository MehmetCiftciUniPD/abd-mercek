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


def test_unmark_puts_the_duties_back_after_a_failed_price_step(tmp_path):
    # The price step fails before anything that spends quota; the marks must not hide the missed close.
    rp.mark(['saturday'], at('2026-12-12T11:54:00'), tmp_path)
    rp.mark(['close'], at('2026-12-11T23:50:00'), tmp_path)             # Friday's close run
    rp.mark(['close'], at('2026-12-14T22:40:00'), tmp_path)             # Monday's, whose price step fails
    assert rp.plan('schedule', at('2026-12-15T00:29:00'), tmp_path) == []
    assert rp.unmark(['close'], at('2026-12-14T22:45:00'), tmp_path) == ['close']
    doc = json.loads((tmp_path / rp.FILE).read_text())
    assert doc['lastRun'] == {'close': '2026-12-11T23:50:00+00:00', 'saturday': '2026-12-12T11:54:00+00:00'}
    assert rp.plan('schedule', at('2026-12-15T00:29:00'), tmp_path) == ['close']    # the next extra trigger retries


def test_unmark_a_first_mark_removes_it(tmp_path):
    (tmp_path / 'prices.json').write_text(json.dumps({'generatedAt': '2026-12-11T23:55+00:00'}))
    (tmp_path / 'nasdaq-universe.json').write_text(json.dumps({'generatedAt': '2026-12-12T12:10+00:00'}))
    rp.mark(['close'], at('2026-12-14T22:40:00'), tmp_path)
    assert rp.unmark(['close'], at('2026-12-14T22:45:00'), tmp_path) == ['close']
    assert 'close' not in json.loads((tmp_path / rp.FILE).read_text())['lastRun']
    assert rp.plan('schedule', at('2026-12-15T00:29:00'), tmp_path) == ['close']    # falls back to prices.json


def test_unmark_stops_after_the_retry_window(tmp_path):
    rp.mark(['close'], at('2026-12-11T23:50:00'), tmp_path)
    rp.mark(['close'], at('2026-12-14T22:40:00'), tmp_path)
    assert rp.unmark(['close'], at('2026-12-15T10:30:00'), tmp_path) == []           # 12 h 13 min after 22:17
    assert json.loads((tmp_path / rp.FILE).read_text())['lastRun']['close'] == '2026-12-14T22:40:00+00:00'
    assert rp.unmark(['close'], at('2026-12-14T22:45:00'), tmp_path / 'missing') == []   # no file: nothing to do


def test_unmark_keeps_a_slot_that_already_ran(tmp_path):
    # A dispatch (every duty) after Saturday's and Monday's runs: neither slot is put back.
    rp.mark(['saturday'], at('2026-12-12T11:54:00'), tmp_path)
    rp.mark(['close'], at('2026-12-14T23:10:00'), tmp_path)
    rp.mark(['close', 'saturday'], at('2026-12-15T01:00:00'), tmp_path)
    assert rp.unmark(['close', 'saturday'], at('2026-12-15T01:05:00'), tmp_path) == []
    assert json.loads((tmp_path / rp.FILE).read_text())['lastRun']['close'] == '2026-12-15T01:00:00+00:00'


def test_unmark_command_line_and_workflow(tmp_path, capsys):
    rp.mark(['close'], at('2026-12-11T23:50:00'), tmp_path)
    rp.mark(['close'], at('2026-12-14T22:40:00'), tmp_path)
    rp.main(['unmark', 'close', '--now', '2026-12-14T22:45:00+00:00', '--data', str(tmp_path)])
    assert 'retry at the next trigger: close' in capsys.readouterr().out
    text = (ROOT / '.github' / 'workflows' / 'update.yml').read_text()
    assert 'run_plan.py unmark ${{ needs.plan.outputs.duties }} --data .run-plan' in text
    assert 'run_plan.py mark ${{ needs.plan.outputs.duties }} --marks .run-plan/run-plan.json' in text
    assert "steps.prices.outcome == 'failure'" in text and '-retry' in text


def test_mark_starts_from_a_newer_saved_copy(tmp_path):
    # Monday's run marked close at 22:40 and failed after the AI step: its mark is only in the cache copy.
    rp.mark(['close'], at('2026-12-11T23:50:00'), tmp_path)             # the data branch still has Friday's
    saved = tmp_path / 'saved'
    saved.mkdir()
    rp.mark(['close'], at('2026-12-14T22:40:00'), saved)
    rp.mark(['close', 'saturday'], at('2026-12-15T01:00:00'), tmp_path, [saved / rp.FILE, tmp_path / 'missing.json'])
    doc = json.loads((tmp_path / rp.FILE).read_text())
    assert doc['previous']['close'] == '2026-12-14T22:40:00+00:00'
    assert rp.unmark(['close'], at('2026-12-15T01:05:00'), tmp_path) == []   # Monday's slot already ran
    assert json.loads((tmp_path / rp.FILE).read_text())['lastRun']['close'] == '2026-12-15T01:00:00+00:00'
