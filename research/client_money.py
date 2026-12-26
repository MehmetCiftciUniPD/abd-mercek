"""Companies whose cash is mostly their customers' (Wise, dLocal), outside the financial sector.

Money customers keep with them is on the balance sheet as cash, against a liability, and every deposit counts as operating
cash. Wise read an enterprise value of -4.6 billion, EV/EBITDA of -7.7 and a free cash flow yield of 63% (2026-12-26). How
much is the company's own is not in Yahoo's rows, so nothing is computed from that cash or that cash flow, nor
Altman's Z, which would count what customers may withdraw as a sign of distress.

The mark: cash well above what owners and lenders put in, short-term liabilities above a year's revenue, and a business that
earns money (a young biotech holds cash above its equity too, from advance payments, but that cash is its own to spend).
"""
FIELDS = ('ocf', 'fcf', 'cash')
CASH_TO_CAPITAL = 1.25
OWED_TO_REVENUE = 1.0


def holds(flows, bal):
    need = [flows.get('revenue'), flows.get('operating'), bal.get('cash'), bal.get('equity'), bal.get('currentLiabilities')]
    if None in need or need[0] <= 0 or need[1] <= 0:
        return False
    capital = max(bal['equity'], 0) + (bal.get('debt') or 0)
    return bal['cash'] > CASH_TO_CAPITAL * capital and bal['currentLiabilities'] > OWED_TO_REVENUE * flows['revenue']


def bare(vals):
    return {**vals, **dict.fromkeys(FIELDS)} if vals else vals


def strip(rec):
    """The record without cash and cash flow, for the ratios only; the stored statements are not changed."""
    return {**rec, **{kind: {p: bare(v) for p, v in (rec.get(kind) or {}).items()} for kind in ('annual', 'quarterly')},
            'ttm': bare(rec.get('ttm'))}
