# Implementation status — ABD Mercek

Branch: `feature/mercek-research-upgrade` (not merged, not published).
Master status: `bist-mercek/docs/IMPLEMENTATION_STATUS.md`.

| Task | State | Evidence |
|---|---|---|
| Health: not-run comparison is not ok | Tested with fixtures; verified on current data (`doğrulanmadı`) | `tests/test_health.py` |
| Health: reporting-period freshness | Tested with fixtures; verified on current data | same |
| SEC Form 4 / 13F | Blocked: `SEC_USER_AGENT` | health shows `yapılandırma gerekli` |
| Test CI | Implemented; runs on push | `.github/workflows/tests.yml` |
| Pairs: MacKinnon p, BH q over 717 tests (0 pass), out-of-sample re-test, rolling z history | Deployed and verified 2026-11-30 | rollback 20261130-142716 |
| Backtest: missing next-month return not counted as 0% (0 cases today) | Deployed | same |
| Reversible releases (`research/release.sh`, data branch backup) | Verified | `docs/ROLLBACK.md` |

Next: SEC activation once `SEC_USER_AGENT` is set; SEC Company Facts vs Yahoo validation; point-in-time S&P 500 membership.
