#!/usr/bin/env bash
# Build the static site and push it to the gh-pages branch (served by GitHub Pages).
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
# In CI, a run that started before a release would otherwise publish its older code: fast-forward to the
# latest main first when that is possible (it is not when this run holds unpushed commits).
if [ "${GITHUB_ACTIONS:-}" = "true" ] && git -C "$root" fetch -q --depth 50 origin main 2>/dev/null; then
  if [ "$(git -C "$root" rev-parse HEAD)" != "$(git -C "$root" rev-parse FETCH_HEAD)" ] && git -C "$root" merge-base --is-ancestor HEAD FETCH_HEAD; then
    git -C "$root" merge -q --ff-only FETCH_HEAD && echo "publish: fast-forwarded to the latest main before building"
  fi
fi
python3 "$root/research/site.py"
work="$(mktemp -d)"
cp -a "$root/site/dist/." "$work/"
# Keep the live site (last known good) when the new build is clearly smaller (partial or failed collection).
if git -C "$root" fetch -q --depth 1 origin gh-pages 2>/dev/null; then
  python3 "$root/research/publish_guard.py" "$work" "git:$root:FETCH_HEAD" || { rm -rf "$work"; exit 1; }
fi
cd "$work"
git init -q -b gh-pages
git add -A
git -c user.name="${GIT_AUTHOR_NAME:-ABD Mercek}" -c user.email="${GIT_AUTHOR_EMAIL:-noreply@anthropic.com}" commit -q -m "Publish static site"
# Reuse the checkout's credentials (GitHub Actions stores them as an extra header).
header="$(git -C "$root" config --get-regexp '^http\..*\.extraheader$' | head -1 | cut -d' ' -f2- || true)"
if [ -n "$header" ]; then
  git -c http.extraheader="$header" push -f "$(git -C "$root" remote get-url origin)" gh-pages
else
  git push -f "$(git -C "$root" remote get-url origin)" gh-pages
fi
rm -rf "$work"
