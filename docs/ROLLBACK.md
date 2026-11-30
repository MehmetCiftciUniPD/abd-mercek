# Releases and rollback

Changes are developed on `feature/mercek-research-upgrade` and released with

```bash
bash research/release.sh
```

which, before changing anything, pushes two branches (tag pushes are refused by the
session's git proxy):

- `rollback/main-<stamp>`: main before the release
- `rollback/pages-<stamp>`: the site that was live

It then merges main into the branch, runs the syntax check and `pytest`, fast-forwards
main (never force-pushes it) and publishes. List releases with
`git ls-remote origin 'refs/heads/rollback/*'`.

Undo the site only (instant, gh-pages is a build output):

```bash
bash research/rollback.sh <stamp>
```

Undo the site and the code (adds one commit whose tree equals the tagged main; history kept):

```bash
bash research/rollback.sh <stamp> --code
```

Note: a code rollback also restores the data files of that moment; the next scheduled
run refreshes them. Scheduled runs publish again on their own, so after a site-only
rollback either roll back the code too or fix forward.

ABD only: the release also backs up the `data` branch as `rollback/data-<stamp>`;
`LOCAL_DATA=1 bash research/release.sh` publishes the data regenerated locally with the
released code (after `data-branch.sh pull` and the relevant scripts). Rollback restores
the data branch too.
