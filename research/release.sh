#!/usr/bin/env bash
# Reversible release: feature branch -> main -> published site.
#
#   bash research/release.sh            # release feature/mercek-research-upgrade
#   bash research/rollback.sh <stamp>   # undo (see docs/ROLLBACK.md)
#
# Before anything changes, two branches are pushed (the session's git proxy
# refuses tag pushes, so rollback points are branches):
#   rollback/main-<stamp>   the main commit before the merge
#   rollback/pages-<stamp>  the gh-pages commit that was live
# main is only fast-forwarded or merged (never force-pushed); the site is
# published only when tests pass.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
branch="${1:-feature/mercek-research-upgrade}"
cd "$root"
[ -z "$(git status --porcelain)" ] || { echo "Uncommitted changes; commit or stash first." >&2; exit 1; }
stamp="$(date -u +%Y%m%d-%H%M%S)"
git fetch -q origin main
git fetch -q --depth 1 origin gh-pages
pages="$(git rev-parse FETCH_HEAD)"
git push -q origin "$(git rev-parse origin/main):refs/heads/rollback/main-$stamp" "$pages:refs/heads/rollback/pages-$stamp"
echo "rollback points: rollback/main-$stamp rollback/pages-$stamp"
git checkout -q "$branch"
git merge -q origin/main -m "Merge main into $branch before release" || { echo "Merge conflict: resolve on $branch, then rerun." >&2; exit 1; }
python3 -m py_compile research/*.py
python3 -m pytest -q tests
git push -q origin "$branch"
git checkout -q main
git merge -q --ff-only origin/main
git merge -q --ff-only "$branch"
git push -q origin main
git checkout -q "$branch"
bash research/data-branch.sh pull && bash research/publish-site.sh
echo "released $stamp; undo with: bash research/rollback.sh $stamp"
