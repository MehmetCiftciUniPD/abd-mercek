#!/usr/bin/env bash
# Undo a release made by research/release.sh.
#
#   bash research/rollback.sh <stamp>          # put the previous site back on gh-pages (instant)
#   bash research/rollback.sh <stamp> --code   # also revert main to the tagged commit with a new commit
#
# The site rollback force-pushes gh-pages (it is a build output, rebuilt on
# every publish). The code rollback never rewrites main: it adds one commit
# whose tree equals rollback/main-<stamp>, so the history stays intact.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
stamp="${1:?usage: rollback.sh <stamp> [--code]}"
cd "$root"
git fetch -q origin "refs/tags/rollback/pages-$stamp:refs/tags/rollback/pages-$stamp" "refs/tags/rollback/main-$stamp:refs/tags/rollback/main-$stamp"
header="$(git config --get-regexp '^http\..*\.extraheader$' | head -1 | cut -d' ' -f2- || true)"
if [ -n "$header" ]; then
  git -c http.extraheader="$header" push -f origin "rollback/pages-$stamp^{commit}:refs/heads/gh-pages"
else
  git push -f origin "rollback/pages-$stamp^{commit}:refs/heads/gh-pages"
fi
echo "site restored to rollback/pages-$stamp"
if [ "${2:-}" = "--code" ]; then
  [ -z "$(git status --porcelain)" ] || { echo "Uncommitted changes; commit or stash first." >&2; exit 1; }
  git fetch -q origin main
  git checkout -q main && git merge -q --ff-only origin/main
  git read-tree -u --reset "rollback/main-$stamp"
  git commit -q -m "Roll back main to rollback/main-$stamp"
  git push -q origin main
  echo "main reverted to the tree of rollback/main-$stamp (new commit, history kept)"
fi
