#!/usr/bin/env bash
# Data snapshots live on the 'data' branch as a single, history-free commit, so the
# daily refresh does not grow the repository. main holds code only.
#   bash research/data-branch.sh pull   # fetch the latest snapshot into data/
#   bash research/data-branch.sh push   # replace the 'data' branch with the current data/
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
remote="$(git -C "$root" remote get-url origin)"
header="$(git -C "$root" config --get-regexp '^http\..*\.extraheader$' | head -1 | cut -d' ' -f2- || true)"
gitc() { if [ -n "$header" ]; then git -c http.extraheader="$header" "$@"; else git "$@"; fi; }
case "${1:-}" in
  pull)
    if gitc -C "$root" fetch -q --depth 1 origin data 2>/dev/null; then
      mkdir -p "$root/data"
      git -C "$root" archive FETCH_HEAD data | tar -x -C "$root"
      echo "data/ restored from the data branch ($(ls "$root/data" | wc -l) files)"
    else
      echo "no data branch yet; keeping the local data/"
    fi
    ;;
  push)
    work="$(mktemp -d)"
    mkdir -p "$work/data"
    cp -a "$root/data/." "$work/data/"
    cd "$work"
    git init -q -b data
    git add -A
    git -c user.name="${GIT_AUTHOR_NAME:-github-actions[bot]}" -c user.email="${GIT_AUTHOR_EMAIL:-41898282+github-actions[bot]@users.noreply.github.com}" \
      commit -q -m "Data snapshot $(date -u +%Y-%m-%dT%H:%MZ)"
    gitc push -q -f "$remote" data
    rm -rf "$work"
    echo "data branch replaced"
    ;;
  *) echo "usage: $0 pull|push" >&2; exit 2 ;;
esac
