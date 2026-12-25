"""One-off items inside continuing profit: marked beside the P/E, never taken out of it.

FIS shows a P/E of 3.7 because 2,214 of its 3,463 million came in one quarter from the sale of an equity holding; the
page called the share cheap. What counts as one-off is a judgement, so the P/E stays on reported profit and the page
says what is in it. Two signs, both from Yahoo's own rows:

normal: "Normalized Income", profit without the items Yahoo classes as unusual, net of tax and of discontinued operations,
less what goes to preferred and participating shares: Yahoo's row is before it, the P/E's profit after it (EQPT, PURR).
equity: "Earnings From Equity Interest Net Of Tax" when a single quarter holds most of it (Yahoo does not class it as
unusual).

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


def signs(rec, stays, bal, period=None, flows=None):
    """{'normal': profit without unusual items, 'equity': [quarter, amount]} with the signs that are large; {} for none.

    stays: continuing profit the P/E uses (discontinued.py). Not judged with many outside owners: Yahoo's unusual items are
    the whole business's, the profit is the listed shareholders' (HLNE). A normalized loss is dropped when operating
    profit covers the interest: Yahoo's row is then wrong (CME: -184 million against 4,415)."""
    kept = (rec.get('oneoff') or {}).get('annual' if period else 'quarterly') or {}
    if not stays or stays <= 0 or (listed_part.minority(bal) or 0) >= listed_part.MIN_MINORITY:
        return {}
    qs = [period] if period else sorted(rec.get('quarterly') or {}, reverse=True)[:4]
    rows = [kept.get(q) or [None, None] for q in qs]
    out = {}
    if len(rows) == (1 if period else 4) and all(x[0] is not None for x in rows):
        normal = round(sum(x[0] for x in rows), 1)
        core = (flows or {}).get('operating')
        wrong = normal <= 0 and core is not None and core - ((flows or {}).get('interest') or 0) > 0
        if abs(normal - stays) >= LARGE * stays and not wrong:
            out['normal'] = normal
    if not period and len(rows) == 4:
        equity = [x[1] or 0 for x in rows]
        i = max(range(4), key=lambda k: abs(equity[k]))
        rest = sum(abs(v) for k, v in enumerate(equity) if k != i) / 3
        if abs(equity[i]) >= LARGE * stays and abs(equity[i]) >= SPIKE * rest:
            out['equity'] = [qs[i], equity[i]]
    return out
