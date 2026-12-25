"""Rows of Yahoo's income statement that contradict each other: known faults, each checked inside one period.

repair: Yahoo takes "Otherunder Preferred Stock Dividend" off the profit of the common shareholders. For ARES that row
holds the dividends paid to the common shares themselves (the two-class EPS calculation), so 527 million of net income
became a loss of 602 million while EPS stayed at +1.71. "Average Dilution Earnings" adds the amount back in the same
period. Then net income less the real preferred dividends is used, and the record lists the period under `commonFixed`.
The real participating shares of others (SKWD, TPG: under half of net income) and negative adjustments (CARG) stay.

zeros / fill_zeros: the same row can hold the whole net income, which leaves 0 (CENX, 2026-06-30: 249.3 million in the
company's report). Only the period's EPS shows it, and that comes from the version store: 249.3 / 2.39 is the diluted
share count. Without such an EPS the 0 stays (TKO 2022, before the merger: EPS 0).

eps_against: a loss with a positive EPS. Yahoo fills some fourth quarters with the year less nine months of figures on
another share count (DMRA: -201 million and +2.90). Dilution cannot turn a loss into a gain, so such an EPS is not
shown and not used; the stored figure stays. The reverse (a profit, a diluted loss) is possible with warrants (CIFR).
"""

NET, COMMON = 'Net Income', 'Net Income Common Stockholders'
PREFERRED, OTHER = 'Preferred Stock Dividends', 'Otherunder Preferred Stock Dividend'
BACK, DILUTED = 'Average Dilution Earnings', 'Diluted NI Availto Com Stockholders'
KINDS = ('annual', 'quarterly')


def _wrong(rows):
    net, common, other, back, diluted = (rows.get(k) for k in (NET, COMMON, OTHER, BACK, DILUTED))
    if None in (net, common, other, diluted) or net <= 0 or other <= 0.5 * net or diluted <= common:
        return False
    if back is None:      # not listed when nothing else is diluted: the gap itself
        back = diluted - common
    return 0.5 * other <= back <= 1.1 * other


def repair(raw):
    """(raw with the wrong rows replaced, {kind: [periods]}); raw itself is not changed."""
    out, fixed = dict(raw), {}
    for kind in KINDS:
        block = dict(raw.get(kind) or {})
        for p, rows in block.items():
            if _wrong(rows):
                block[p] = {**rows, COMMON: rows[NET] - (rows.get(PREFERRED) or 0)}
                fixed.setdefault(kind, []).append(p)
        out[kind] = block
    return out, {k: sorted(v) for k, v in fixed.items()}


def zeros(raw):
    """{kind: {period: net income less preferred dividends, millions}} where Yahoo leaves nothing to the common shares."""
    out = {}
    for kind in KINDS:
        for p, rows in (raw.get(kind) or {}).items():
            net, other = rows.get(NET), rows.get(OTHER)
            if rows.get(COMMON) == 0 and net and net > 0 and other and other >= 0.99 * net:
                out.setdefault(kind, {})[p] = round((net - (rows.get(PREFERRED) or 0)) / 1e6, 1)
    return out


def fill_zeros(rec, found):
    """Put the `zeros` that EPS and diluted shares confirm into the record; True when something changed."""
    changed = False
    for kind, periods in (found or {}).items():
        for p, value in periods.items():
            row = (rec.get(kind) or {}).get(p) or {}
            eps, shares = row.get('eps'), row.get('shares')
            if row.get('netIncome') != 0 or not eps or eps <= 0 or not shares or abs(value / eps / shares - 1) > 0.05:
                continue
            row['netIncome'] = value
            marks = rec.setdefault('commonFixed', {})
            marks[kind] = sorted({*marks.get(kind, []), p})
            normal = ((rec.get('oneoff') or {}).get(kind) or {}).get(p)
            if normal and normal[0] is not None:       # oneoff.py had taken the same amount off
                normal[0] = round(normal[0] + value, 1)
            changed = True
    return changed


def eps_against(rec):
    out = {}
    for kind in KINDS:
        bad = [p for p, v in (rec.get(kind) or {}).items() if (v.get('netIncome') or 0) < 0 < (v.get('eps') or 0)]
        if bad:
            out[kind] = sorted(bad)
    return out


def ttm_eps_wrong(rec):
    """Whether the four quarters of the TTM column hold such an EPS."""
    return bool(set(eps_against(rec).get('quarterly', [])) & set(sorted(rec.get('quarterly') or {}, reverse=True)[:4]))
