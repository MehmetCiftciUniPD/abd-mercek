"""Equity of the parent's shareholders where Yahoo leaves it at 0.

For some companies with outside owners Yahoo's "Stockholders Equity" is 0 although total equity and the minority interest
are both there (PAGP: total 13,681 million, minority 12,206, stockholders' 0; XE after its listing). P/B, ROE and
debt/equity were then blank or absurd, and the whole equity counted as the outside owners'. The parent's part is total
equity less the minority interest. Only a (near) 0 is replaced: where Yahoo gives two real figures that differ (LLY 2024,
MLCO), its own row stays, unless the sheet does not balance with it (balance_rows.py). The record lists the periods under `equityFixed`.
"""

EQUITY, COMMON, PREFERRED = 'Stockholders Equity', 'Common Stock Equity', 'Preferred Stock Equity'
TOTAL, MINORITY, ASSETS = 'Total Equity Gross Minority Interest', 'Minority Interest', 'Total Assets'


def missing(rows):
    """The parent's equity when Yahoo's row is 0 beside it, else None."""
    equity, total, minority, assets = (rows.get(k) for k in (EQUITY, TOTAL, MINORITY, ASSETS))
    if None in (equity, total, minority, assets) or assets <= 0 or abs(equity) > 0.001 * assets:
        return None
    parent = total - minority
    return parent if abs(parent - equity) > 0.005 * assets else None


def repair(raw):
    """(raw with the parent's equity filled in, {kind: [periods]}); raw itself is not changed."""
    out, fixed = dict(raw), {}
    for kind in ('annual', 'quarterly'):
        block = dict(raw.get(kind) or {})
        for p, rows in block.items():
            parent = missing(rows)
            if parent is None:
                continue
            block[p] = {**rows, EQUITY: parent}
            # The common row is 0 as well (XE): without preferred shares it is the same figure.
            if abs(rows.get(COMMON) or 0) <= 0.001 * rows[ASSETS] and not rows.get(PREFERRED):
                block[p][COMMON] = parent
            fixed.setdefault(kind, []).append(p)
        out[kind] = block
    return out, {k: sorted(v) for k, v in fixed.items()}
