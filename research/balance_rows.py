"""Balance-sheet rows of a period Yahoo has read only in part.

A company's newest quarter sometimes arrives half read, and three rows are then wrong although nothing is missing:

- debt: the borrowings are swept into "Other Non Current Liabilities" and "Total Debt" keeps the leases only (IART
  2026-09: 175.7 million after 2,048.9, with the same total liabilities; ZBIO 1.2 after 297.9; ALGT 2026-06). It is left
  blank, with the long-term debt: the leases are not the debt. A real repayment has no such rise of the other
  liabilities (SNDK, ABVX), nor has a company that never had more than leases.
- equity: "Stockholders Equity" holds a component of it (IART: 2,468.4 beside total equity 1,066.6, which is assets less
  liabilities). Where the quarter before had no outside owners, the parent's equity is that total.
- liabilities: the row repeats total assets (ROIV: "liabilities and equity"). They are assets less equity less the
  outside owners' part, all three given by Yahoo.

Debt and equity are compared with the quarter before; a year is too long for that (TXRH repaid a loan and its other
liabilities grew for years), so an annual period follows its own quarter.

The record lists what was changed under `sheetFixed` ({kind: {period: [fields]}}).
"""
from datetime import date

from parent_equity import ASSETS, COMMON, EQUITY, MINORITY, PREFERRED, TOTAL

DEBT, LEASES, LONG, CURRENT = 'Total Debt', 'Capital Lease Obligations', 'Long Term Debt', 'Current Debt'
LIABILITIES, OTHER = 'Total Liabilities Net Minority Interest', 'Other Non Current Liabilities'
SWEPT = 0.5          # part of the borrowings that must have moved to the other liabilities
SAME = 0.005         # equal figures, as a part of total assets


def borrowed(rows):
    """Debt beyond leases, None when Yahoo does not give the total."""
    return None if rows.get(DEBT) is None else rows[DEBT] - (rows.get(LEASES) or 0)


def leases_only(rows, before):
    """Whether the borrowings of the earlier period `before` are now among the other liabilities, not in the debt row."""
    if rows.get(DEBT) is None or rows.get(LONG) or rows.get(CURRENT) or abs(borrowed(rows)) > 0.01 * abs(rows[DEBT]):
        return False
    owed = borrowed(before)
    if not owed or owed <= 0 or owed <= SAME * (rows.get(ASSETS) or 0) or rows.get(OTHER) is None:
        return False
    return rows[OTHER] - (before.get(OTHER) or 0) >= SWEPT * owed


def true_equity(rows, before):
    """Total equity where the shareholders' row is larger, the sheet only balances with the total and the period before
    had no outside owners (both rows equal), else None."""
    if not before or None in (before.get(EQUITY), before.get(TOTAL)) or abs(before[EQUITY] - before[TOTAL]) > SAME * (before.get(ASSETS) or 0):
        return None
    equity, total, assets, owed = (rows.get(k) for k in (EQUITY, TOTAL, ASSETS, LIABILITIES))
    if None in (equity, total, assets, owed) or assets <= 0 or rows.get(MINORITY):
        return None
    return total if equity - total > SAME * assets and abs(assets - owed - total) <= SAME * assets else None


def true_liabilities(rows):
    """Liabilities where Yahoo's row repeats total assets beside a real equity, else None."""
    assets, owed, equity = (rows.get(k) for k in (ASSETS, LIABILITIES, EQUITY))
    if None in (assets, owed, equity) or assets <= 0 or abs(assets - owed) > 1e-6 * assets or equity <= SAME * assets:
        return None
    rest = assets - equity - (rows.get(MINORITY) or 0)
    return rest if rest > 0 else None


def near(p, q):
    """Whether two period ends are at most three quarters apart (a partial quarter or two in between)."""
    return abs((date.fromisoformat(p) - date.fromisoformat(q)).days) <= 290


def repair(raw):
    """(raw with these rows put right or blank, {kind: {period: [fields]}}); raw itself is not changed."""
    out, fixed = dict(raw), {}
    for kind in ('quarterly', 'annual'):
        block, good, last = dict(raw.get(kind) or {}), None, None
        for p in sorted(block):
            rows, changed = dict(block[p]), []
            twin = fixed.get('quarterly', {}).get(p, []) if kind == 'annual' else None
            equity = true_equity(rows, last) if twin is None else rows.get(TOTAL) if 'equity' in twin and rows.get(EQUITY) != rows.get(TOTAL) else None
            if equity is not None:
                rows[EQUITY] = equity
                if not rows.get(PREFERRED):
                    rows[COMMON] = equity
                changed.append('equity')
            owed = true_liabilities(rows)
            if owed is not None:
                rows[LIABILITIES] = owed
                changed.append('liabilities')
            if (good and near(p, good[0]) and leases_only(rows, good[1])) if twin is None else 'debt' in twin and rows.get(DEBT) is not None and not rows.get(LONG):
                rows[DEBT] = rows[LONG] = None
                changed.append('debt')
            elif rows.get(DEBT) is not None:
                good = p, rows
            if rows.get(EQUITY) is not None and rows.get(TOTAL) is not None:
                last = rows
            if changed:
                block[p] = rows
                fixed.setdefault(kind, {})[p] = changed
        out[kind] = block
    return out, fixed
