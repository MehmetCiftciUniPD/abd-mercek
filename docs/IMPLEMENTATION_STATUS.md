# Implementation status — ABD Mercek

Branch: `feature/mercek-research-upgrade` (not merged, not published).
Master status: `bist-mercek/docs/IMPLEMENTATION_STATUS.md`.

| Task | State | Evidence |
|---|---|---|
| Health: not-run comparison is not ok | Tested with fixtures; verified on current data (`doğrulanmadı`) | `tests/test_health.py` |
| Health: reporting-period freshness | Tested with fixtures; verified on current data | same |
| SEC Form 4 / 13F | Blocked: `SEC_USER_AGENT` | health shows `yapılandırma gerekli` |
| Test CI | Implemented; runs on push | `.github/workflows/tests.yml` |

Next: A4 (missing returns), A6 (pairs FDR + out-of-sample), SEC activation once configured.
