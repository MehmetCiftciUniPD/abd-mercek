#!/usr/bin/env bash
# Build the static site and push it to the gh-pages branch (served by GitHub Pages).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
PY=python3
"$PY" -c "import sys" >/dev/null 2>&1 || PY=python
export PYTHONUTF8=1
# In CI, a run that started before a release would otherwise publish its older code: fast-forward to the
# latest main first when that is possible (it is not when this run holds unpushed commits).
if [ "${GITHUB_ACTIONS:-}" = "true" ] && git -C "$root" fetch -q --depth 50 origin main 2>/dev/null; then
  if [ "$(git -C "$root" rev-parse HEAD)" != "$(git -C "$root" rev-parse FETCH_HEAD)" ] && git -C "$root" merge-base --is-ancestor HEAD FETCH_HEAD; then
    git -C "$root" merge -q --ff-only FETCH_HEAD && echo "publish: fast-forwarded to the latest main before building"
  fi
fi
"$PY" "$root/research/site.py"
work="$(mktemp -d)"
cp -a "$root/site/dist/." "$work/"
# Keep the live site (last known good) when the new build is clearly smaller (partial or failed collection).
# The live tree is fetched with retries and pinned to its commit; when it cannot be read nothing is published
# (until 2026-12-19 a failed fetch skipped the guard silently).
live=""
for try in 1 2 3; do
  if git -C "$root" fetch -q --depth 1 origin gh-pages; then live="$(git -C "$root" rev-parse FETCH_HEAD)"; break; fi
  echo "publish: gh-pages could not be fetched (try $try of 3)" >&2
  [ "$try" = 3 ] || sleep $((10 * try))
done
if [ -z "$live" ]; then
  echo "publish: the live site could not be read; keeping it" >&2
  rm -rf "$work"; exit 1
fi
"$PY" "$root/research/publish_guard.py" "$work" "git:$root:$live" || { rm -rf "$work"; exit 1; }
cd "$work"
git init -q -b gh-pages
git add -A
git -c user.name="${GIT_AUTHOR_NAME:-ABD Mercek}" -c user.email="${GIT_AUTHOR_EMAIL:-noreply@anthropic.com}" commit -q -m "Publish static site"
# Reuse the checkout's credentials (GitHub Actions stores them as an extra header).
header="$(git -C "$root" config --get-regexp '^http\..*\.extraheader$' | head -1 | cut -d' ' -f2- || true)"
# Retried (2026-12-18 21:32 UTC: GitHub timed out once on BIST's push and that run's site was lost). The lease makes a
# retry fail instead of overwriting a site published after $live was read.
push() {
  if [ -n "$header" ]; then
    git -c http.extraheader="$header" push --force-with-lease="gh-pages:$live" "$(git -C "$root" remote get-url origin)" gh-pages
  else
    git push --force-with-lease="gh-pages:$live" "$(git -C "$root" remote get-url origin)" gh-pages
  fi
}
pushed=""
for try in 1 2 3; do
  if push; then pushed=1; break; fi
  echo "publish: gh-pages could not be pushed (try $try of 3)" >&2
  [ "$try" = 3 ] || sleep $((20 * try))
done
cd "$root"
rm -rf "$work"
[ -n "$pushed" ] || exit 1
