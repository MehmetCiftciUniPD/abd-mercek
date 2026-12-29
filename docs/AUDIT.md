# ABD Mercek — audit (2026-11-29)

The combined audit of both Mercek sites, with the master plan, lives in the BIST
repository: `MehmetCiftciUniPD/bist-mercek` → `docs/AUDIT.md`,
`docs/IMPLEMENTATION_PLAN.md`. ABD-specific findings:

| # | Finding | Status |
|---|---|---|
| A1 | Second-source price comparison reported `ok` when nothing was compared. | fixed (`doğrulanmadı`), test |
| A2 | Statement freshness measured collection time, not the reporting period. | fixed (new reporting-period check; median latest quarter 60 days old, 0 older than 180), test |
| A3 | SEC Form 4 / 13F empty: repository variable `SEC_USER_AGENT` not set. | the owner reports the secret added (2026-12-29); readers reworked before their first real run; confirmed once `insiders.json` and `institutions.json` are on the data branch |
| A4 | `research/backtest.py:81` fills a missing next-month return with 0. | **fixed** (2026-11-30, rollback 20261130-142716): a missing next-month return is no longer counted as 0%; it is reported (0 cases today) |
| A5 | Backtests use today's S&P 500 members (survivorship). | **fixed** (2026-11-30): point-in-time membership (`membership.py`); each month uses that date's members, 94 of 167 departed names priced, unpriced ones listed, so the bias is reduced, not removed (warning stays on the site); today's-members result kept only as a comparison. Departed series are also price-checked on their membership window (20261203-124111) |
| A6 | Pairs: 1,453 tests at 5% without FDR; hedge ratio and z-history on the same window. | **fixed**: MacKinnon p, BH q over all tests, out-of-sample re-test with next-close fills, hedge-ratio stability (`pairs@3`) |
| A7 | Yahoo fundamentals not reconciled with SEC Company Facts. | blocked: needs `SEC_USER_AGENT` (SEC Company Facts) |
| A8 | History-free `data` branch keeps no statement vintages. | **fixed** (`vintages.py`, 2026-12-03): append-only `statement-vintages.json` (new, filled and revised versions dated by retrieval day, `as_of()` reader); a lost store is never restarted silently and the data branch is not replaced without it. Versions exist from 2026-12-03 on; earlier restatements cannot be recovered from Yahoo |
| A9 | No tests. | fixed: `tests/`, `.github/workflows/tests.yml` |
| A10 | No check of the Yahoo daily series for data errors (no price limit to test against). | **fixed** (`price_checks.py`, 20261203-122759): spikes, split-like jumps (cut only with a Yahoo split record), frozen closes; SW and FERG start at their NYSE listing. price-checks@2 (2026-12-03): on Nasdaq the spike rule flagged 69 real news round trips (nearly all on 2–900 times normal volume, e.g. ARM 2024-02-12) and the stale rule cut shares pinned at a pending takeover price (PAYO, RNW); a spike must now be ≥ 6 robust SD (MAD) of the share's own prior 60 sessions (unknown scale on a new listing still flags) on volume under 5× normal, and an unchanged price traded at ≥ half the usual, varying volume is not stale; next-session fills wait up to 5 sessions for a share without a price. Validator findings (a second print hidden by the first, unchecked first sessions, quarterly-expiry volume, repeated volume rows, a missed SNDK month) fixed and tested. Nasdaq cuts 84 (live) → 51, S&P unchanged on all 503 shares |
| A11 | Backtest traded at the month-end close that produced the signal, with one fixed 0.1% cost and no liquidity or capacity check (master prompt §11). | **fixed** (`execution.py`, backtest@6): trades at the next session's close; low/base/high cost scenarios (0.03/0.10/0.25% per traded dollar, assumptions) with gross, net and annual cost per strategy; capacity from the 60-day traded value known at each decision date; the old same-close result is kept as a comparison. The robustness class uses the high scenario |

Owner action for A3: Settings → Secrets and variables → Actions → **Secrets** (preferred: masked in the
public logs) or Variables → `SEC_USER_AGENT` = an application name and a contact e-mail (SEC fair-access
policy), e.g. `Mercek Research you@example.com`. `update.yml` reads `secrets.SEC_USER_AGENT`, falling back
to `vars.SEC_USER_AGENT`. Do not write it into any file. With the GitHub CLI:
`gh secret set SEC_USER_AGENT --repo MehmetCiftciUniPD/abd-mercek` (it prompts for the value).
