"""Companies with more than one listed share class (GOOGL and GOOG, FOXA and FOX).

Yahoo gives every class the whole company's market value, so a sum or a map over the list counts the company twice.
`secondary` names the classes to leave out there; each class keeps its own row, price and ratios in the list.

`class_cap` corrects a class whose value rests on a wrong share count: Yahoo's 41.3 billion for FOXA (2026-12-28) is 560
million shares at its price, the other class's 27.4 billion is 417 million, the statements have 428 million. The class
that disagrees with both gets the statements' count at its own price."""

TOL = 0.15   # a count this far from the statements' and from the other class's is wrong


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x


def groups(members, fund):
    """[[symbol, ...]] of the companies with several classes in the list: the same SEC id, or the same long name at Yahoo."""
    by = {}
    for m in members:
        s = m['symbol']
        key = m.get('cik') or ((fund.get(s) or {}).get('info') or {}).get('longName')
        if key:
            by.setdefault(key, []).append(s)
    return [g for g in by.values() if len(g) > 1]


def secondary(members, fund, prices):
    """{class: the company's most traded class} of all other classes."""
    out = {}
    for g in groups(members, fund):
        first = max(g, key=lambda s: ((prices.get(s) or {}).get('adv') or 0))
        out.update({s: first for s in g if s != first})
    return out


def class_cap(sym, group, fund, prices, count):
    """The company's value (millions) at this class's price when Yahoo's is on a wrong count, else None.
    count: the statements' newest number of shares (millions)."""
    def implied(s):
        cap, close = ((fund.get(s) or {}).get('info') or {}).get('marketCap'), (prices.get(s) or {}).get('close')
        return cap / 1e6 / close if _num(cap) and _num(close) and close > 0 else None
    own, others = implied(sym), [n for n in (implied(s) for s in group if s != sym) if n]
    if not own or not count or not others:
        return None
    if abs(own / count - 1) <= TOL or not any(abs(n / count - 1) <= TOL and abs(own / n - 1) > TOL for n in others):
        return None
    return round(count * prices[sym]['close'], 1)
