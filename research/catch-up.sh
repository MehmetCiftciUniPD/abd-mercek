#!/usr/bin/env bash
# A release during a scheduled run changes the calculation, but the run's files in data/ came from the code it was
# checked out with (the AI step alone takes twenty minutes after the scores). This takes the latest main and, when a
# script in research/ changed, redoes everything that needs no download, so old results never replace the released
# ones on the data branch or meet a newer page. Nothing changed on main: nothing is done.
#   bash research/catch-up.sh          # before the health check and the data push
#   bash research/catch-up.sh --push   # before publishing: also stores the redone files on the data branch,
#                                      # unless a release has stored its own data there since this run did
# A script that fails keeps its previous file (files are written whole) and leaves a warning.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"
cd "$root"
export PYTHONUTF8=1
if ! git fetch -q --depth 50 origin main; then
  echo "::warning::catch-up: main could not be read; going on with this run's code"
  exit 0
fi
before="$(git rev-parse HEAD)"
after="$(git rev-parse FETCH_HEAD)"
if [ "$before" = "$after" ]; then echo "catch-up: main has not moved"; exit 0; fi
if ! git merge-base --is-ancestor "$before" "$after"; then
  echo "::warning::catch-up: main cannot be fast-forwarded; going on with this run's code"
  exit 0
fi
git merge -q --ff-only "$after"
echo "catch-up: fast-forwarded ${before:0:8} -> ${after:0:8}"
if git diff --quiet "$before" "$after" -- 'research/*.py'; then echo "catch-up: no calculation changed"; exit 0; fi
if ! git diff --quiet "$before" "$after" -- requirements.txt; then "$PY" -m pip install -q -r requirements.txt || true; fi
# A hand release may have stored its own data since this run's push (LOCAL_DATA=1): that is newer and may hold downloads
# this run does not have, so it is taken, never replaced.
if [ "${1:-}" = "--push" ]; then
  stored="$(cat "$(git rev-parse --absolute-git-dir)/data-pushed" 2>/dev/null || true)"
  if ! git fetch -q --depth 1 origin data || [ -z "$stored" ] || [ "$(git rev-parse FETCH_HEAD)" != "$stored" ]; then
    echo "catch-up: the data branch is not this run's any more; using its data"
    bash research/data-branch.sh pull
    exit 0
  fi
fi
redo() {
  echo "catch-up: ${MERCEK_UNIVERSE:-sp500} $*"
  "$PY" "research/$1" "${@:2}" || echo "::warning::catch-up: $1 (${MERCEK_UNIVERSE:-sp500}) failed; its earlier file stays"
}
# The order of the workflow; every one of these reads data/ and .cache/ only.
redo fundamentals.py --offline
for s in risk smc sector-macro backtest pairs; do redo "$s.py"; done
redo earnings.py --offline
for s in scorecard confidence; do redo "$s.py"; done
if [ -f data/nasdaq-universe.json ]; then
  export MERCEK_UNIVERSE=nasdaq
  redo fundamentals.py --offline
  redo risk.py
  redo smc.py
  redo earnings.py --offline
  for s in scorecard confidence; do redo "$s.py"; done
  unset MERCEK_UNIVERSE
fi
if [ "${1:-}" = "--push" ] && ! DATA_LEASE="$stored" bash research/data-branch.sh push; then
  echo "::warning::catch-up: the data branch changed meanwhile; publishing its data"
  bash research/data-branch.sh pull
fi
