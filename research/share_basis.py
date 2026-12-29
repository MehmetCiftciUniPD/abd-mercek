"""Balance-sheet share counts on today's split basis.

After a stock split Yahoo restates EPS and diluted average shares of past periods, but often leaves the share count of
the balance sheet as it was filed (SNDK 8:1 on 2026-11-20: 144 million on 2026-09-30 against 1,138 million now; SNEX
3:2 on 2026-07-20: 79 and then 120 million). Read as they are, such counts look like a large share issue: the wrong
share row on the page and a false "shares increased" in the Piotroski score.

`aligned(rec)` returns {kind: {period: count}} for the periods whose stored count has to be converted. The stored
figures are never changed. Per period, newest first, the count times the product of the 0..n latest splits after the
period end is compared with the next newer count (the newest with Yahoo's current share count) and the nearest wins, so a
period Yahoo did restate stays as it is. Spin-offs, which Yahoo records as splits without any change of the count (DELL
2021), therefore change nothing either. Ratios between 5:6 and 6:5 are ignored: they cannot be told from real issues
and buybacks.
"""
import math

KINDS = ('annual', 'quarterly')
SMALL = 1.2      # smaller ratios are not converted
AGREE = 1.1      # count and diluted average of one period on the same basis
ISSUE = 1.6      # a larger step between two periods is read as a split even then (CLBK: both figures on the old basis)
FIT = 1.35       # the newest count must come this close to a current one, else the basis is unknown


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0


def _far(a, b):
    return abs(math.log(a / b))


def aligned(rec):
    """{kind: {period: count or None}}; None: a split falls after the period and its basis cannot be told."""
    splits = sorted((d, r) for d, r in rec.get('splits') or [] if _num(r) and _far(r, 1) >= math.log(SMALL))
    if not splits:
        return {}
    info = rec.get('info') or {}
    now = info['sharesOutstanding'] / 1e6 if _num(info.get('sharesOutstanding')) else None
    # All classes together, at Yahoo's own price (SENEA: 24.7 million A shares of 33.9 million).
    mcap, pe, eps = info.get('marketCap'), info.get('trailingPE'), info.get('trailingEps')
    price = info.get('currentPrice') or (pe * eps if _num(pe) and _num(eps) else None)
    every = mcap / 1e6 / price if _num(mcap) and _num(price) else None
    rows = sorted(((p, kind, v) for kind in KINDS for p, v in (rec.get(kind) or {}).items() if _num(v.get('sharesOut'))),
                  key=lambda x: x[0], reverse=True)
    out, ref = {}, None
    for period, kind, v in rows:
        count = v['sharesOut']
        after = [r for d, r in splits if d > period]
        options = [count * math.prod(after[len(after) - k:]) for k in range(len(after) + 1)]
        if ref is None and after:
            # Several share classes: Yahoo's current count holds one of them, the diluted average all.
            for candidate in (now, every, v.get('shares')):
                if _num(candidate) and min(_far(x, candidate) for x in options) <= math.log(FIT):
                    ref = candidate
                    break
            else:
                out.setdefault(kind, {})[period] = None
                continue
        best = min(options, key=lambda x: _far(x, ref)) if after else count
        # A real issue next to a small split: when the period's own diluted average (restated with EPS) agrees with the
        # stored count and the gap to the newer count is one an issue can explain, the count stays.
        own = v.get('shares')
        if best != count and _num(own) and _far(count, own) <= math.log(AGREE) and _far(count, ref) <= math.log(ISSUE):
            best = count
        if best != count:
            out.setdefault(kind, {})[period] = round(best, 2)
        ref = best
    return out


def before_merger(rec, period):
    """The quarter's own count where the newest balance sheet carries one from after its date (THRM: 54.5 million shares, issued
    for a merger closed in October, beside September's equity of 721 and a diluted average of 30.7), else None. The quarter
    before has the average's count, and Yahoo's own book value per share is the equity over the average."""
    quarterly, info = rec.get('quarterly') or {}, rec.get('info') or {}
    qs = sorted(quarterly, reverse=True)
    if len(qs) < 2 or qs[0] != period:
        return None
    now, last = quarterly[qs[0]], quarterly[qs[1]]
    count, own, equity, pb, price = now.get('sharesOut'), now.get('shares'), now.get('equity'), info.get('priceToBook'), info.get('currentPrice')
    if not all(_num(x) and x > 0 for x in (count, own, equity, pb, price, last.get('sharesOut'))) or count <= 1.1 * own:
        return None
    return own if _far(last['sharesOut'], own) < 0.05 and _far(equity * pb / price, own) < 0.05 else None


def count_at(rec, period):
    """Balance-sheet share count (millions) of one period on today's basis, or None."""
    fixes = aligned(rec)
    own = before_merger(rec, period)
    if own:
        return own
    for k in KINDS:
        n = fixes.get(k, {}).get(period, ((rec.get(k) or {}).get(period) or {}).get('sharesOut'))
        if _num(n):
            return n
    return None


def newest_count(rec):
    """Newest balance-sheet share count (millions) on today's basis, or None."""
    fixes = aligned(rec)
    rows = [(p, fixes.get(k, {}).get(p, v.get('sharesOut'))) for k in KINDS for p, v in (rec.get(k) or {}).items()]
    rows = [x for x in rows if _num(x[1])]
    return max(rows)[1] if rows else None


def with_aligned(rec, kind, period, fixes=None):
    """The period's figures with `sharesOut` on today's basis (a copy; the record keeps Yahoo's figure)."""
    vals = rec[kind][period]
    fix = (aligned(rec) if fixes is None else fixes).get(kind, {})
    return {**vals, 'sharesOut': fix[period]} if period in fix else vals


def eps_twice(rec):
    """{kind: [periods]} whose EPS Yahoo divided by a split twice.

    ASST, 1:20 on 2026-02-06: the diluted average of 2026-09-30 is 4.5 million against 98 million on the balance sheet and
    121 million now, so EPS reads 104.80 where the company reported 5.46. A period counts when its balance-sheet count
    (on today's basis) is the diluted average divided by the ratio of the latest one or more recorded splits, and
    Yahoo's current count sides with the balance sheet. ADRs keep one ratio throughout and their current count is the
    diluted one (VEON), so they are not touched. Share classes (usually two to three times apart) and a single quarter
    with a large issue at its end can look the same, so only splits of 4:1 or more count, and two periods must agree.
    """
    splits = sorted((d, r) for d, r in rec.get('splits') or [] if _num(r) and _far(r, 1) >= math.log(4))
    now = (rec.get('info') or {}).get('sharesOutstanding')
    if not splits or not _num(now):
        return {}
    fixes, counts, diluted = aligned(rec), {}, []
    for kind in KINDS:
        for p, v in (rec.get(kind) or {}).items():
            count = fixes.get(kind, {}).get(p, v.get('sharesOut'))
            if _num(count):
                counts[p] = count
            if _num(v.get('shares')):
                diluted.append((kind, p, v['shares']))
    if not counts or not diluted:
        return {}
    latest = max(diluted, key=lambda x: x[1])[2]
    # Nearer to the balance sheet, not within a fixed distance: ASST sells shares every quarter.
    if _far(now / 1e6, counts[max(counts)]) >= _far(now / 1e6, latest):
        return {}
    ratios = [math.prod(r for _, r in splits[k:]) for k in range(len(splits))]
    out = {}
    for kind, p, n in diluted:
        if p in counts and any(_far(counts[p] * r, n) <= math.log(1.25) for r in ratios):
            out.setdefault(kind, []).append(p)
    return {k: sorted(v) for k, v in out.items()} if len({p for v in out.values() for p in v}) > 1 else {}
