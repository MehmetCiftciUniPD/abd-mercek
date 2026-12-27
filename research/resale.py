"""Equipment that is bought to be sold again: the sales belong in free cash flow.

CAR (car rental) buys cars for 13.7 billion a year and sells used ones for 11.4. Yahoo's free cash flow takes off the purchases
only, so the page showed a yield of -216% where the fleet really cost 2.4 billion. Counted when the sale of property and
equipment is at least 30% of capital expenditure in every one of the last four quarters (2026-12: CAR, DE, GM, LYFT, SBLK
of 1,355 companies); one large sale is no business (SGRY, PENN) and stays out. Yahoo's row in the table does not change.

Ships count too (SBLK, whose fleet also got a little smaller). If one quarter lacks the row the rule does not hold and the
plain figure returns.
"""
OPERATING, SPENT, SOLD = 'Operating Cash Flow', 'Capital Expenditure', 'Sale Of PPE'
SHARE = 0.3


def recurring(raw):
    """{'end': latest quarter, 'sold': millions of the last four quarters} or None."""
    quarters = {p: rows for p, rows in (raw.get('quarterly') or {}).items() if rows.get(OPERATING) is not None}
    last = sorted(quarters, reverse=True)[:4]
    pairs = [(-(quarters[p].get(SPENT) or 0), quarters[p].get(SOLD) or 0) for p in last]
    if len(pairs) < 4 or any(spent <= 0 or sold < SHARE * spent for spent, sold in pairs):
        return None
    return {'end': last[0], 'sold': round(sum(sold for _, sold in pairs) / 1e6, 1)}
