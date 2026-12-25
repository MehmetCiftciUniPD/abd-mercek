"""Profit of businesses a company has sold or is selling (discontinued operations), kept apart from the statements.

Net income holds the gain on the sale: KMB earned 1,793 million in the September 2026 quarter, 1,395 of it from the
business it sold, and its P/E read 10.4 instead of 19.6. The next owner gets that profit, so P/E uses the continuing part.

Only Yahoo's own row counts. When it is empty the other rows can still leave a difference, but that is no evidence: a
fourth quarter is computed from the year, and its continuing part can be restated while the total is not (MIDD, CARG).

A record holds {kind: {period: millions}} without zero periods; {} means looked and found none. A record without the field
was fetched before this existed, and nothing is taken off.
"""
import listed_part

ROW = 'Net Income Discontinuous Operations'
LARGE = 0.10      # part of net income from which an amount that cannot be divided leaves the P/E blank

CONFIRM = 0.10    # distance from Yahoo's EPS that still confirms it


def periods(raw):
    out = {}
    for kind in ('annual', 'quarterly'):
        for p, rows in (raw.get(kind) or {}).items():
            v = round((rows.get(ROW) or 0) / 1e6, 1)
            if v:
                out.setdefault(kind, {})[p] = v
    return out


def of(rec, period=None):
    """Discontinued profit (millions) of the last four quarters, or of the year `period`."""
    found = rec.get('discontinued') or {}
    if period:
        return (found.get('annual') or {}).get(period, 0)
    qs = sorted(rec.get('quarterly') or {}, reverse=True)[:4]
    return round(sum((found.get('quarterly') or {}).get(q, 0) for q in qs), 1)


def continuing(net, sold, bal, implied=None):
    """Net income of the business that stays. None when it is unknown: the row counts outside owners' part too, so with
    many of them (PAGP) a large amount cannot be divided, unless Yahoo's EPS confirms the difference (RDWR, FORTY); a
    small one is left in. implied: net income by Yahoo's trailing EPS (value of the shares / its P/E)."""
    if net is None or not sold:
        return net
    if (listed_part.minority(bal) or 0) >= listed_part.MIN_MINORITY:
        if implied and abs((net - sold) / implied - 1) <= CONFIRM:
            return round(net - sold, 1)
        return None if abs(sold) > LARGE * abs(net) else net
    return round(net - sold, 1)
