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
PY=python3
"$PY" -c "import sys" >/dev/null 2>&1 || PY=python
export PYTHONUTF8=1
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
"$PY" -m py_compile research/*.py
"$PY" -m pytest -q tests
node tests/frontend/freshness.test.cjs
node tests/frontend/tv.test.cjs
node tests/frontend/lazylist.test.cjs
node tests/frontend/urlstate.test.cjs
node tests/frontend/smcfilters.test.cjs
node tests/frontend/calendar.test.cjs
# Frontend smoke test on the site about to be published (skipped only when Playwright is absent).
"$PY" research/site.py >/dev/null
if node -e "require('playwright')" 2>/dev/null; then
  "$PY" research/serve.py 8798 site/dist >/dev/null 2>&1 & server=$!
  sleep 1
  # Another server on the port would be tested instead of this build (2026-12-30: the script then stopped without a word).
  kill -0 $server 2>/dev/null || { echo "Port 8798 is taken: stop the other server. Nothing was released." >&2; exit 1; }
  if ! BASE_URL=http://127.0.0.1:8798 node tests/frontend/smoke.cjs; then
    kill $server; echo "Frontend smoke test failed: nothing was released." >&2; exit 1
  fi
  kill $server
else
  echo "Playwright not installed: frontend smoke test skipped (CI runs it)."
fi
git push -q origin "$branch"
git checkout -q main
git merge -q --ff-only origin/main
git merge -q --ff-only "$branch"
git push -q origin main
git checkout -q "$branch"
# LOCAL_DATA=1: data/ was regenerated here with the released code; replace the data branch with it
# (backed up above as rollback/data-<stamp>) instead of publishing the older snapshot.
if [ "${LOCAL_DATA:-0}" = "1" ]; then
  DATA_LEASE="$data" bash research/data-branch.sh push
else
  bash research/data-branch.sh pull
fi
bash research/publish-site.sh
echo "released $stamp; undo with: bash research/rollback.sh $stamp"
