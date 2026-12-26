"""Profit of businesses a company has sold or is selling (discontinued operations), kept apart from the statements.

Net income holds the gain on the sale: KMB earned 1,793 million in the September 2026 quarter, 1,395 of it from the
business it sold, and its P/E read 10.4 instead of 19.6. The next owner gets that profit, so P/E uses the continuing part.

Only Yahoo's own row counts. When it is empty the other rows can still leave a difference, but that is no evidence: a
fourth quarter is computed from the year, and its continuing part can be restated while the total is not (MIDD, CARG).

A record holds {kind: {period: millions}} without zero periods; {} means looked and found none. A record without the field
was fetched before this existed, and nothing is taken off.

The cash of those businesses is in Yahoo's free cash flow too: operating cash flow is the total, while capital expenditure is
that of the continuing part (the sold part's investing is one row of its own). `cash` holds it (discontinuedCash).
"""
import statistics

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


CASH_ROW = 'Cash From Discontinued Operating Activities'
CASH_KEPT = 'Cash Flow From Continuing Operating Activities'
IMPOSSIBLE = 0.05    # free above operating cash flow by more than this part of the quarters' sizes added up

UNSPENT = 0.10       # usual spending missing from the figure, as a part of those sizes


def cash_periods(raw):
    """Operating cash (millions) of the discontinued part: total less continuing, or Yahoo's own row without those.

    A difference counts only in a record that has a discontinued row somewhere."""
    blocks = [rows for kind in ('annual', 'quarterly') for rows in (raw.get(kind) or {}).values()]
    if not any(rows.get(ROW) or rows.get(CASH_ROW) for rows in blocks):
        return {}
    out = {}
    for kind in ('annual', 'quarterly'):
        for p, rows in (raw.get(kind) or {}).items():
            total, kept = rows.get('Operating Cash Flow'), rows.get(CASH_KEPT)
            v = round((total - kept if total is not None and kept is not None else rows.get(CASH_ROW) or 0) / 1e6, 1)
            if v:
                out.setdefault(kind, {})[p] = v
    return out


def free_cash(rec, flows, period=None):
    """(free cash flow, cash of the sold part taken off, divided cash left in because of the other quarters) of the last four quarters or a year.

    It is taken off only when every quarter is divided, or the result is a mixture: APTV's sold part used 133 million in the
    one quarter that is, and what it earned before stays in. The oldest quarter tells (after the sale there is nothing to
    divide). A last quarter that shows the whole year's figure is not divided: OXY 926, HON 333, MIDD 65.6.

    None when Yahoo leaves capital expenditure empty and still gives more free than operating cash (HON 286 of 117 million
    in September 2026): spending cannot add cash."""
    fcf = flows.get('fcf')
    if fcf is None:
        return None, 0, 0
    kind = 'annual' if period else 'quarterly'
    ps = [period] if period else sorted(rec.get('quarterly') or {}, reverse=True)[:4]
    rows = [(rec.get(kind) or {}).get(p) or {} for p in ps]
    extra = sum(max(r['fcf'] - r['ocf'], 0) for r in rows if r.get('capex') is None and None not in (r.get('fcf'), r.get('ocf')))
    if extra > IMPOSSIBLE * sum(abs(r.get('fcf') or 0) for r in rows):
        return None, 0, 0
    # The same row empty and nothing taken off: the spending of the other quarters says whether that matters (ENLT spends
    # about 720 million a quarter; its March quarter showed free cash equal to operating cash).
    spent = [-r['capex'] for r in rows if r.get('capex') is not None]
    bare = sum(r.get('capex') is None and r.get('fcf') is not None and r.get('fcf') == r.get('ocf') for r in rows)
    if spent and bare * statistics.median(spent) > UNSPENT * sum(abs(r.get('fcf') or 0) for r in rows):
        return None, 0, 0
    found = (rec.get('discontinuedCash') or {}).get(kind) or {}
    sold = round(sum(found.get(p, 0) for p in ps), 1)
    first = found.get(ps[-1], 0) if ps else 0
    year = ((rec.get('discontinuedCash') or {}).get('annual') or {}).get(ps[-1]) if ps and not period else None
    if not first or (year and abs(first - year) <= 0.01 * abs(year)):
        return fcf, 0, round(sum(abs(found.get(p, 0)) for p in ps), 1)
    return round(fcf - sold, 1), sold, 0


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
