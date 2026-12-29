"""One-off items inside continuing profit: marked beside the P/E, never taken out of it.

FIS shows a P/E of 3.7 because 2,214 of its 3,463 million came in one quarter from the sale of an equity holding; the
page called the share cheap. What counts as one-off is a judgement, so the P/E stays on reported profit and the page
says what is in it. Three signs, all from Yahoo's own rows:

normal: "Normalized Income", profit without the items Yahoo classes as unusual, net of tax and of discontinued operations,
less what goes to preferred and participating shares: Yahoo's row is before it, the P/E's profit after it (EQPT, PURR).
equity: "Earnings From Equity Interest Net Of Tax" when a single quarter holds most of it (Yahoo does not class it as
unusual).
tax: income tax that is a gain, mostly past losses booked as an asset at once (LYFT: 2,854 of 2,810 million, P/E 2.2, with a
loss before tax). Yahoo leaves it in its normalized income.

A record holds {'quarterly': {period: [normal, equity]}, 'annual': {...}} for the last four quarters and the last year.
"""
import listed_part

NORMAL = 'Normalized Income'
EQUITY = 'Earnings From Equity Interest Net Of Tax'
TOTAL, COMMON = 'Net Income', 'Net Income Common Stockholders'
LARGE = 0.25       # of continuing profit
SPIKE = 4          # one quarter against the average size of the other three


def _normal(rows):
    value = rows.get(NORMAL)
    if value is None or rows.get(TOTAL) is None or rows.get(COMMON) is None:
        return value
    return value - (rows[TOTAL] - rows[COMMON])


def periods(raw):
    out = {}
    for kind, n in (('annual', 1), ('quarterly', 4)):
        for p in sorted(raw.get(kind) or {}, reverse=True)[:n]:
            rows = raw[kind][p]
            if rows.get(NORMAL) is not None or rows.get(EQUITY):
                out.setdefault(kind, {})[p] = [None if v is None else round(v / 1e6, 1) for v in (_normal(rows), rows.get(EQUITY))]
    return out


OPERATING, REPORTED = 'Operating Income', 'Total Operating Income As Reported'


def recurring(raw):
    """{'end': latest quarter, 'cost': millions} for charges Yahoo leaves out of operating income in every quarter.

    Yahoo's operating income is before what it calls special charges. TRUP has 23 to 24 million of them in each of the last
    four quarters, so they are a running cost and 122 million of operating income is really 28. Counted when all four
    gaps are above zero, the smallest is half the largest or more, and together they are 10% of operating income."""
    quarters = raw.get('quarterly') or {}
    last = sorted(quarters, reverse=True)[:4]
    pairs = [(quarters[p].get(OPERATING), quarters[p].get(REPORTED)) for p in last]
    if len(pairs) < 4 or any(None in x for x in pairs):
        return None
    gaps = [a - b for a, b in pairs]
    if min(gaps) <= 0 or min(gaps) < 0.5 * max(gaps) or sum(gaps) < 0.1 * abs(sum(a for a, _ in pairs)):
        return None
    return {'end': last[0], 'cost': round(sum(gaps) / 1e6, 1)}


def with_quarter(rec, newer):
    """The record with a reported quarter the tables lack (newer_quarter.py). What in it is unusual is not known yet, so it
    counts as ordinary and the signs speak only of the three quarters before it."""
    kept = rec.get('oneoff') or {}
    return {**rec, 'quarterly': {**(rec.get('quarterly') or {}), newer['end']: {}},
            'oneoff': {**kept, 'quarterly': {**(kept.get('quarterly') or {}), newer['end']: [newer['netIncome'], None]}}}


def _tax_gain(rec, stays, flows, fresh):
    """{'tax': [gain, pretax profit]} when it is large. With a quarter the tables lack (fresh) the P/E's year holds only
    three quarters of the table: their tax counts, the year's pretax profit is unknown. Many outside owners do not matter
    here: in such a company the listed corporation is the one that pays, or books, the tax (CVNA)."""
    tax, pretax = flows.get('tax'), flows.get('pretax')
    if fresh:
        known = [rec['quarterly'][q].get('tax') for q in sorted((q for q, x in rec['quarterly'].items() if x), reverse=True)[:3]]
        tax, pretax = (None if len(known) < 3 or None in known else round(sum(known), 1)), None
    elif pretax is None:
        return {}
    return {'tax': [-tax, pretax]} if tax is not None and -tax >= LARGE * stays else {}


def signs(rec, stays, bal, period=None, flows=None, fresh=False):
    """{'normal': profit without unusual items, 'equity': [quarter, amount], 'tax': [gain, pretax profit]} with the signs that are large; {} for none.

    stays: continuing profit the P/E uses (discontinued.py). Not judged with many outside owners: Yahoo's unusual items are
    the whole business's, the profit is the listed shareholders' (HLNE). A normalized loss is dropped when operating
    profit covers the interest: Yahoo's row is then wrong (CME: -184 million against 4,415)."""
    kept = (rec.get('oneoff') or {}).get('annual' if period else 'quarterly') or {}
    if not stays or stays <= 0:
        return {}
    gain = _tax_gain(rec, stays, flows or {}, fresh)
    if (listed_part.minority(bal) or 0) >= listed_part.MIN_MINORITY:
        return gain
    qs = [period] if period else sorted(rec.get('quarterly') or {}, reverse=True)[:4]
    rows = [kept.get(q) or [None, None] for q in qs]
    out = {}
    if len(rows) == (1 if period else 4) and all(x[0] is not None for x in rows):
        normal = round(sum(x[0] for x in rows), 1)
        core = (flows or {}).get('operating')
        wrong = normal <= 0 and core is not None and core - ((flows or {}).get('interest') or 0) > 0
        # The year-end quarter's normalized profit comes from the same faulty total as its operating income (ENTG: 471.3 beside
        # a reported 49.4, while the other quarters' two figures agree).
        odd = rec.get('yearQuarter') or {}
        if odd.get('operating') and not odd.get('gross') and odd.get('end') in qs:
            wrong = True
        if abs(normal - stays) >= LARGE * stays and not wrong:
            out['normal'] = normal
    if not period and len(rows) == 4:
        equity = [x[1] or 0 for x in rows]
        i = max(range(4), key=lambda k: abs(equity[k]))
        rest = sum(abs(v) for k, v in enumerate(equity) if k != i) / 3
        if abs(equity[i]) >= LARGE * stays and abs(equity[i]) >= SPIKE * rest:
            out['equity'] = [qs[i], equity[i]]
    # Other items took more off the profit than the tax added (GPC: ordinary profit 246, reported 31): its P/E is not too low.
    return out if out.get('normal', 0) > stays else {**out, **gain}
