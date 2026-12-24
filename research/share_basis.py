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
    rows = sorted(((p, kind, v) for kind in KINDS for p, v in (rec.get(kind) or {}).items() if _num(v.get('sharesOut'))),
                  key=lambda x: x[0], reverse=True)
    out, ref = {}, None
    for period, kind, v in rows:
        count = v['sharesOut']
        after = [r for d, r in splits if d > period]
        options = [count * math.prod(after[len(after) - k:]) for k in range(len(after) + 1)]
        if ref is None and after:
            # Several share classes: Yahoo's current count holds one of them, the diluted average all.
            for candidate in (now, v.get('shares')):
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


def with_aligned(rec, kind, period, fixes=None):
    """The period's figures with `sharesOut` on today's basis (a copy; the record keeps Yahoo's figure)."""
    vals = rec[kind][period]
    fix = (aligned(rec) if fixes is None else fixes).get(kind, {})
    return {**vals, 'sharesOut': fix[period]} if period in fix else vals
