"""Rows of Yahoo's income statement that contradict each other: two known faults, both checked inside one period.

repair: Yahoo takes "Otherunder Preferred Stock Dividend" off the profit of the common shareholders. For ARES that row
holds the dividends paid to the common shares themselves (the two-class EPS calculation), so 527 million of net income
became a loss of 602 million while EPS stayed at +1.71. "Average Dilution Earnings" adds the amount back in the same
period. Then net income less the real preferred dividends is used, and the record lists the period under `commonFixed`.
The real participating shares of others (SKWD, TPG: under half of net income) and negative adjustments (CARG) stay.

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
