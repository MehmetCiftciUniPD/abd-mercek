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
git fetch -q --depth 1 origin data
data="$(git rev-parse FETCH_HEAD)"
git push -q origin "$(git rev-parse origin/main):refs/heads/rollback/main-$stamp" "$pages:refs/heads/rollback/pages-$stamp" "$data:refs/heads/rollback/data-$stamp"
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
# LOCAL_DATA=1: data/ was regenerated here with the released code; replace the data branch with it
# (backed up above as rollback/data-<stamp>) instead of publishing the older snapshot.
if [ "${LOCAL_DATA:-0}" = "1" ]; then
  bash research/data-branch.sh push
else
  bash research/data-branch.sh pull
fi
bash research/publish-site.sh
echo "released $stamp; undo with: bash research/rollback.sh $stamp"
