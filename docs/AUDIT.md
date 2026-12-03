# ABD Mercek — audit (2026-11-29)

The combined audit of both Mercek sites, with the master plan, lives in the BIST
repository: `MehmetCiftciUniPD/bist-mercek` → `docs/AUDIT.md`,
`docs/IMPLEMENTATION_PLAN.md`. ABD-specific findings:

| # | Finding | Status |
|---|---|---|
| A1 | Second-source price comparison reported `ok` when nothing was compared. | fixed (`doğrulanmadı`), test |
| A2 | Statement freshness measured collection time, not the reporting period. | fixed (new reporting-period check; median latest quarter 60 days old, 0 older than 180), test |
| A3 | SEC Form 4 / 13F empty: repository variable `SEC_USER_AGENT` not set. | owner action; health says `yapılandırma gerekli` |
| A4 | `research/backtest.py:81` fills a missing next-month return with 0. | confirmed, open |
| A5 | Backtests use today's S&P 500 members (survivorship). | confirmed limitation (warned on site), open |
| A6 | Pairs: 1,453 tests at 5% without FDR; hedge ratio and z-history on the same window. | confirmed, open |
| A7 | Yahoo fundamentals not reconciled with SEC Company Facts. | suspected, open |
| A8 | History-free `data` branch keeps no statement vintages. | by design; point-in-time store open |
| A9 | No tests. | fixed: `tests/`, `.github/workflows/tests.yml` |

Owner action for A3: Settings → Secrets and variables → Actions → **Secrets** (preferred: masked in the
public logs) or Variables → `SEC_USER_AGENT` = an application name and a contact e-mail (SEC fair-access
policy), e.g. `Mercek Research you@example.com`. `update.yml` reads `secrets.SEC_USER_AGENT`, falling back
to `vars.SEC_USER_AGENT`. Do not write it into any file. With the GitHub CLI:
`gh secret set SEC_USER_AGENT --repo MehmetCiftciUniPD/abd-mercek` (it prompts for the value).
