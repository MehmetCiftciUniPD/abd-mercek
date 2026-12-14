"""Which duties a scheduled run should do (called by the first job of update.yml).

GitHub starts scheduled runs hours late and drops some (2026-12: ABD runs 5.5-9.5 h late; BIST lost 4 of 11
triggers in four days). So the workflow has extra triggers, and no trigger means a fixed job any more: every
scheduled run asks this script what is due and does only that. A duty is due when its slot has passed since it
last ran:

  close     22:17 UTC Monday-Friday    after the New York close: the whole collection, AI analyses (20)
  saturday  06:41 UTC Saturday         larger fundamentals and earnings batches, Nasdaq list, 13F, AI (45)

Nothing due: the run stops after this check (no collection, no quota). A dispatch does every duty. `mark`
records the duties a run takes in data/run-plan.json when it starts (written to the data branch with the
snapshot), so a duty whose step fails is not retried on every extra trigger (the AI step spends the free
OpenRouter quota); it is retried at its next slot. Before the first mark, the product of each duty dates its
last run (FALLBACK). The plan job reads the data branch (data-branch.sh), the only place data lives.

The exception is `unmark`: when the price step fails, nothing after it has run (no AI quota spent), so the workflow
puts the run's marks back (each mark keeps the one it replaced in `previous`) and the next extra trigger retries,
instead of the day's close waiting for the next weekday. Only within RETRY_HOURS of a duty's slot, so a source that
stays down costs at most about six short runs.

  python research/run_plan.py plan [--event schedule|workflow_dispatch] [--now ISO] [--data DIR]
  python research/run_plan.py mark close saturday
  python research/run_plan.py unmark close saturday --data .run-plan
"""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = 'run-plan.json'
# duty: (hour, minute, weekdays with Monday = 0), UTC, as the cron lines of update.yml
SLOTS = {
    'close': (22, 17, range(5)),
    'saturday': (6, 41, (5,)),
}
FALLBACK = {'close': 'prices.json', 'saturday': 'nasdaq-universe.json'}
RETRY_HOURS = 12


def last_slot(now, hour, minute, weekdays):
    """The latest slot time at or before `now`."""
    day = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if day > now:
        day -= timedelta(days=1)
    while day.weekday() not in weekdays:
        day -= timedelta(days=1)
    return day


def stamp(value):
    """An ISO time (with or without offset) as UTC; None when missing or unreadable."""
    try:
        t = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def last_runs(data, extra=()):
    """duty -> time it last ran: the latest mark in data/run-plan.json and in `extra` (copies of it saved as soon as
    a run starts), else the generatedAt of the duty's product."""
    def read(path):
        try:
            return json.loads(Path(path).read_text())
        except (OSError, ValueError):
            return {}
    marked = [read(data / FILE).get('lastRun') or {}] + [read(x).get('lastRun') or {} for x in extra]
    out = {}
    for duty in SLOTS:
        times = [t for t in (stamp(m.get(duty)) for m in marked if m.get(duty)) if t]
        out[duty] = max(times) if times else stamp(read(data / FALLBACK[duty]).get('generatedAt'))
    return out


def plan(event, now, data, extra=()):
    """Sorted list of due duties."""
    if event == 'workflow_dispatch':
        return sorted(SLOTS)
    runs = last_runs(data, extra)
    return sorted(d for d, slot in SLOTS.items() if runs[d] is None or runs[d] < last_slot(now, *slot))


def mark(duties, now, data, extra=()):
    """Mark `duties` as taken at `now`. `extra`: copies saved by earlier runs that never reached the data branch
    (a run that failed after its mark); each duty starts from its latest mark in any copy."""
    path = data / FILE
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        doc = {}
    before = dict(doc.get('lastRun') or {})
    for x in extra:
        try:
            other = json.loads(Path(x).read_text()).get('lastRun') or {}
        except (OSError, ValueError, AttributeError):
            continue
        for d, t in other.items():
            if d in SLOTS and stamp(t) and (not stamp(before.get(d)) or stamp(t) > stamp(before[d])):
                before[d] = t
    runs = {**before, **{d: now.isoformat(timespec='seconds') for d in duties}}
    # The marks these duties replace, for unmark (a duty never marked before has none).
    previous = {**(doc.get('previous') or {}), **{d: before.get(d) for d in duties}}
    sys.path.insert(0, str(ROOT / 'research'))
    import contract
    meta = contract.envelope('US', as_of=now, sources=['GitHub Actions planlı çalışmaları'],
                             coverage={'duties': len(runs)}, validation='not_validated', methodology='run-plan@1',
                             limitations=['Görevin başladığı zamandır, başarıyla bittiği değil.'])
    path.write_text(json.dumps({**meta, 'lastRun': dict(sorted(runs.items())), 'previous': dict(sorted(previous.items()))},
                               ensure_ascii=False, indent=1) + '\n')


def unmark(duties, now, data):
    """Put back the marks these duties had before this run, so the next trigger takes them again; only within
    RETRY_HOURS of the duty's slot. Returns the duties put back."""
    path = data / FILE
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    runs, previous, done = dict(doc.get('lastRun') or {}), doc.get('previous') or {}, []
    for d in duties:
        slot = last_slot(now, *SLOTS[d])
        if d not in runs or now - slot > timedelta(hours=RETRY_HOURS):
            continue
        if previous.get(d) and (stamp(previous[d]) or slot) >= slot:
            continue                    # this slot already ran before this run (a dispatch or a re-run)
        if previous.get(d):
            runs[d] = previous[d]
        else:
            runs.pop(d)
        done.append(d)
    if done:
        path.write_text(json.dumps({**doc, 'lastRun': dict(sorted(runs.items()))}, ensure_ascii=False, indent=1) + '\n')
    return done


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('action', choices=('plan', 'mark', 'unmark'))
    ap.add_argument('duties', nargs='*')
    ap.add_argument('--event', default='schedule')
    ap.add_argument('--now')
    ap.add_argument('--data', default=str(ROOT / 'data'))
    ap.add_argument('--marks', action='append', default=[], help='another copy of run-plan.json to read')
    args = ap.parse_args(argv)
    now = stamp(args.now) if args.now else datetime.now(timezone.utc)
    data = Path(args.data)
    if args.action in ('mark', 'unmark'):
        unknown = set(args.duties) - set(SLOTS)
        if unknown:
            raise SystemExit(f'unknown duties: {sorted(unknown)}')
        if args.action == 'mark':
            mark(args.duties, now, data, args.marks)
        else:
            back = unmark(args.duties, now, data)
            print(f"retry at the next trigger: {' '.join(back) or 'none (past the retry window)'}")
        return
    due = plan(args.event, now, data, args.marks)
    print(f"duties={' '.join(due)}")
    print(f"run={'true' if due else 'false'}")
    for d in SLOTS:
        print(f"{d}={'true' if d in due else 'false'}")
    # the larger weekly batches only on the Saturday duty of a schedule (a dispatch keeps the daily limits)
    print(f"weekly={'true' if 'saturday' in due and args.event != 'workflow_dispatch' else 'false'}")
    runs = last_runs(data, args.marks) if args.event != 'workflow_dispatch' else {}
    print('due: ' + (', '.join(due) or 'nothing') + '; last runs: '
          + ', '.join(f"{d} {runs[d].isoformat(timespec='minutes') if runs.get(d) else '-'}" for d in SLOTS), file=sys.stderr)


if __name__ == '__main__':
    main()
