"""Equity of the common shareholders: total equity without the preferred shares.

The market cap prices only the common shares, and the profit in the scorecard is after preferred dividends. The balance
sheet's equity also holds what preferred shareholders paid in, so P/B and ROE came out too low (PSA: P/B 4.2 instead of
6.2, a third of its equity is preferred). Debt/equity and ROIC keep total equity: there preferred capital is capital.

A record holds {'quarterly': {period: preferred part in millions}, 'annual': {...}}; stored statement figures stay as
Yahoo gives them.
"""

EQUITY, COMMON, PREFERRED = 'Stockholders Equity', 'Common Stock Equity', 'Preferred Stock Equity'


def periods(raw):
    out = {}
    for kind in ('annual', 'quarterly'):
        for p, rows in (raw.get(kind) or {}).items():
            total, common = rows.get(EQUITY), rows.get(COMMON)
            v = total - common if total is not None and common is not None else rows.get(PREFERRED) or 0
            v = round(v / 1e6, 1)
            if v > 0:
                out.setdefault(kind, {})[p] = v
    return out


def of(rec, period):
    """Preferred part of the equity on the balance sheet of `period`; 0 when Yahoo has none."""
    kept = rec.get('preferred') or {}
    for kind in ('quarterly', 'annual'):
        if period in (rec.get(kind) or {}) and period in (kept.get(kind) or {}):
            return kept[kind][period]
    return 0


def common(rec, period, equity):
    return None if equity is None else round(equity - of(rec, period), 1)
