# Implementation status — ABD Mercek

Branch: `feature/mercek-research-upgrade`, released to main with `research/release.sh` (reversible).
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
| Browser smoke test (every tab, company file, failed request) in CI, daily workflow and release; `#SYMBOL` opens on an open page | Deployed; live smoke test passed | rollback 20261130-153924 |
| Point-in-time S&P 500 membership (`research/membership.py`): today's members by addition date + Wikipedia's dated changes (revision 1368675864, last with the table) + names removed after it; renames are not departures | Tested (`tests/test_membership.py`); ~505 members at every month end | rollback 20261130-210507 |
| Backtest on each date's members; 94 of 167 departed names priced, 96% mean coverage (min 92%); 30 unpriced listed, incl. failed banks SIVB and FRC; today's-members result kept as comparison | Verified with real data: momentum 30.1% -> 14.0%/yr, equal weight 13.0% -> 8.4%, reversal 8.0% -> 2.7% | rollback 20261130-210507 |
| Price checks (`research/price_checks.py`, called by `prices.py`): one-day spikes undone next day on calm-market days, split-like jumps, runs of ≥5 identical closes while SPY moved; flagged series start after the last flag | Tested (`tests/test_price_checks.py`); local cache: SW (pre-NYSE history, 41 frozen runs to 2024-06-13) and FERG (to 2021-02-16) flagged, no spikes or split-like jumps | deployed 20261203-122759; series start at listing after the validator review (SW 2024-07-08, FERG 2021-03-08); split-like jumps without a Yahoo split record are reported, not cut; data on the next CI run |
| Departed members' price series checked too (`backtest.check_departed`, membership window only: up to the first trading day after the removal month) | Deployed 20261203-124111; local: only AMTM flagged (spike 2024-09-30), results unchanged to 4 decimals; validator's post-removal case fixed and tested | round 2026-12-03 |
| Statement vintages (`research/vintages.py`, called by `fundamentals.py`): append-only store of every annual/quarterly period, versions dated by retrieval day, `as_of()`; lost-store guard in `fundamentals.py` and `data-branch.sh push`; health check for both universes | Tested (`tests/test_vintages.py`); local seed 4,522 S&P and 7,586 Nasdaq periods, 2.3 MB and 3.5 MB; validator's data-loss and tolerance findings fixed; deployed 20261203-132614, store starts on the next CI run |
| Backtest execution (`research/execution.py`, backtest@6): next-session close fills, low/base/high cost scenarios (0.03/0.10/0.25% per traded dollar), gross/net and annual cost per strategy, capacity from the 60-day traded value at each decision date (`.cache/dollar-volume.pkl`, `departed-dollar-volume.pkl`); same-close result kept as a comparison | Tested (`tests/test_execution.py`: entry day, last month unknown, ADV ignores later volume); local: momentum 14.3% net (15.2% gross, 13.1% high cost; capacity median $406M), reversal 7.3% net vs 3.0% at the signal's own close | deployed 20261203-221827 (round 2026-12-03 22:00 UTC); data with the next CI run |
| Price checks v2 (price-checks@2): spike must be ≥ 6 robust SD (MAD) of the share's own prior 60 sessions (unknown scale still flags) on volume under 5× normal; an unchanged price traded at ≥ half the usual, varying volume (pending cash takeover) is not stale | Tested, validator findings fixed; Nasdaq live file had 69 spikes (nearly all real, heavy volume, e.g. ARM 2024-02-12) and 84 cut series; raw re-run: 11 spikes (new listings and two ordinary-volume cases), 51 cut (ARM, PAYO, RNW kept); S&P unchanged on all 503 (SW, FERG) | same round |

Next: SEC activation once `SEC_USER_AGENT` is set; SEC Company Facts vs Yahoo validation; prices for failed members (SIVB, FRC) from a free source if one exists, otherwise keep them listed as missing.
