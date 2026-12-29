"""The quarter that ends a fiscal year, where Yahoo's rows for it are not that quarter's.

Yahoo has no report for a fourth quarter: it takes the year less the nine months, and three things go wrong (2026-12-29,
found against a second source).

1. The row holds the whole year (SNA 4,743 beside quarters of 1,300; NTRS, RPRX, ATLC, GLXY): the trailing year counted
   nine months twice. The quarter before it alone is over a tenth of the year (or Yahoo's
   own trailing revenue is far below the row), so it cannot be the quarter's. Revenue
   is then what Yahoo's own trailing revenue (market value / P/S) leaves beside the other three, when that is near its
   neighbours; else the trailing figure is empty.
2. The company split up and the nine months were restated without the part that left, the year was not (HON 22,739 beside
   4,929 and 9,143; APTV, MIDD; DD -1,871): the difference holds a year of another business. No trailing revenue or
   operating figure, so no ratio from them. Net income stays: its total is of the same owners before and after.
3. Costs were classified otherwise in the year than in the quarters (CYTK gross margins 0.87, -4.87, 0.80; HLIT, TRS, VCTR):
   no trailing gross profit.

The quarterly rows keep Yahoo's figures; the record says what was done under `yearQuarter`: {'end', 'whole': [rows],
'revenue': the quarter's revenue as derived, 'mixed': True, 'gross': True}. Works on the finished record, any number of times.
"""
FINANCIAL = 'Financial Services'
POSITIVE = ('revenue', 'grossProfit', 'depreciation')                          # rows a quarter cannot have below zero
OPERATING = ('revenue', 'grossProfit', 'operating', 'ebit', 'ebitda', 'depreciation')


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x


def yahoo_revenue(info):
    """Yahoo's trailing revenue in millions, from its market value and P/S; None without both."""
    cap, ps = info.get('marketCap'), info.get('priceToSalesTrailing12Months')
    return cap / ps / 1e6 if _num(cap) and _num(ps) and ps > 0 else None


def margin(rows):
    g, r = rows.get('grossProfit'), rows.get('revenue')
    return g / r if _num(g) and _num(r) and r > 0 else None


def find(rec):
    """What is wrong with the year-end quarter among the last four, or {}."""
    quarterly, annual = rec.get('quarterly') or {}, rec.get('annual') or {}
    qs = sorted(quarterly, reverse=True)
    if not rec.get('ttm') or len(qs) < 5:
        return {}
    i = next((k for k in range(1, 4) if qs[k] in annual), None)       # as the newest quarter it has no later neighbour
    if i is None:
        return {}
    q, year, after, before = quarterly[qs[i]], annual[qs[i]], quarterly[qs[i - 1]], quarterly[qs[i + 1]]
    out, info = {}, rec.get('info') or {}
    known = yahoo_revenue(info) if (rec.get('currency') or 'USD') == 'USD' else None        # the market value is in dollars
    whole = [k for k in POSITIVE if _num(q.get(k)) and _num(year.get(k)) and _num(before.get(k)) and year[k] > 1
             and abs(q[k] / year[k] - 1) < 0.01 and (before[k] > 0.1 * year[k] or k == 'revenue' and known and known < 0.7 * q[k])]
    if whole:
        out['whole'] = whole
    sides = [x.get('revenue') for x in (after, before)]
    if _num(q.get('revenue')) and all(_num(x) and x > 0 for x in sides):
        others = [quarterly[p].get('revenue') for p in qs[:4] if p != qs[i]]
        if 'revenue' in whole:
            left = known - sum(others) if known and all(_num(x) for x in others) else None
            if left is not None and 0.6 * min(sides) <= left <= 1.6 * max(sides):
                out['revenue'] = round(left, 1)
        # Yahoo's ratio may already count a quarter its tables lack (newer_quarter.py): then the two differ for that reason.
        elif info.get('sector') != FINANCIAL and known and known > 10 and not rec.get('newerQuarter') and all(_num(x) for x in others):
            total = sum(others) + q['revenue']
            if (q['revenue'] <= 0 or q['revenue'] > 1.5 * max(sides)) and abs(total / known - 1) > 0.05:
                out['mixed'] = True
    m, b, rest = margin(q), margin(before), [margin(quarterly[p]) for p in qs[:4] if p != qs[i]]
    if not out and m is not None and None not in rest and max(rest) - min(rest) < 0.2 and min(abs(m - x) for x in rest) > 0.4:
        # A company whose margin rose for good looks the same from one side only (IOND): the quarter before must agree,
        # unless the margin is one no business has.
        if not -0.5 <= m <= 1 or b is not None and min(abs(b - x) for x in rest) < 0.15:
            out['gross'] = True
    return {'end': qs[i], **out} if out else {}


def repair(rec):
    """`rec` with its trailing year corrected in place, and the mark set or removed. Returns the mark."""
    found = find(rec)
    if not found:
        rec.pop('yearQuarter', None)
        return {}
    ttm = rec['ttm']
    for k in found.get('whole', []):
        ttm[k] = None
    if 'revenue' in found:
        last = sorted(rec['quarterly'], reverse=True)[:4]
        ttm['revenue'] = round(found['revenue'] + sum(rec['quarterly'][p]['revenue'] for p in last if p != found['end']), 1)
    if found.get('mixed'):
        for k in OPERATING:
            ttm[k] = None
    if found.get('gross'):
        ttm['grossProfit'] = None
    rec['yearQuarter'] = found
    return found
