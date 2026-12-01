"""Publish guard: refuse to replace the live site with a build that looks incomplete.

Compares the new build (site/dist) with the published gh-pages tree:
- the number of companies in data.json (`rows` or `companies`), and
- the number of files in each per-company directory (co/, prices/, smc/, ai/, lab/).
A drop of more than ROW_DROP (rows) or FILE_DROP (files in a directory) means a partial or
failed collection, so the live site (the last known good snapshot) is kept and the run
fails. Set MERCEK_ALLOW_SHRINK=1 for an intentional reduction (e.g. a universe change).

Usage: python research/publish_guard.py <new_dist_dir> <published_dir | git:<repo>:<ref>>
(git:<repo>:<ref> reads the published tree from a fetched ref without checking it out.)
Shared by bist-mercek and abd-mercek (identical file); exit 0 = publish, 1 = refuse.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROW_DROP = 0.10
FILE_DROP = 0.20
DIRS = ('co', 'prices', 'smc', 'ai', 'lab')


def rows(doc):
    """Companies in a site data file: `rows` (ABD) or `companies` (BIST)."""
    return len(doc.get('rows') or doc.get('companies') or [])


def measure(root):
    root = Path(root)
    out = {}
    for name in ('data.json', 'data-nasdaq.json'):
        try:
            out[f'{name}:rows'] = rows(json.loads((root / name).read_text()))
        except (OSError, ValueError, AttributeError):
            pass
    for d in DIRS:
        if (root / d).is_dir():
            out[f'{d}/'] = sum(1 for p in (root / d).iterdir() if p.is_file())
    return out


def measure_git(repo, ref):
    run = lambda *a: subprocess.run(['git', '-C', repo, *a], capture_output=True, text=True)
    files = run('ls-tree', '-r', '--name-only', ref)
    if files.returncode:
        return {}
    out = {}
    for name in ('data.json', 'data-nasdaq.json'):
        shown = run('show', f'{ref}:{name}')
        if shown.returncode == 0:
            try:
                out[f'{name}:rows'] = rows(json.loads(shown.stdout))
            except (ValueError, AttributeError):
                pass
    for line in files.stdout.splitlines():
        top, _, rest = line.partition('/')
        if top in DIRS and rest and '/' not in rest:
            out[f'{top}/'] = out.get(f'{top}/', 0) + 1
    return out


def compare(new, old):
    """List of problems: metrics that shrank beyond the limits (missing in the new build counts as 0)."""
    problems = []
    for key, before in old.items():
        if not before:
            continue
        after = new.get(key, 0)
        limit = ROW_DROP if key.endswith(':rows') else FILE_DROP
        if after < before * (1 - limit):
            problems.append(f'{key} {before} -> {after}')
    return problems


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    new = measure(argv[1])
    old = measure_git(*argv[2][4:].rsplit(':', 1)) if argv[2].startswith('git:') else measure(argv[2])
    if not old:
        print('publish guard: no published site to compare with; publishing')
        return 0
    problems = compare(new, old)
    if problems and os.environ.get('MERCEK_ALLOW_SHRINK') != '1':
        print('publish guard: the new build is smaller than the live site; keeping the live site.')
        for p in problems:
            print('  ' + p)
        if os.environ.get('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
                f.write('**Yayın koruması:** yeni derleme canlı siteden belirgin küçük; yayımlanmadı: ' + '; '.join(problems) + '\n\n')
        return 1
    print('publish guard: ok ' + ', '.join(f'{k} {old.get(k)}->{new.get(k)}' for k in sorted(set(new) | set(old))))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
