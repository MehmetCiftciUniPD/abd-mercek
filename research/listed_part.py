"""Market value of the listed shares alone, for companies whose listed class owns only part of the business.

IBKR, BX, TKO, SPG and some twenty others hold their business through a partnership of which the listed company owns a
part (Up-C, UPREIT). Yahoo's market cap counts the partnership units too (IBKR 1,704 million shares, 453 million of them
listed), while net income and equity are the listed shareholders' part. Dividing one by the other gave
IBKR a P/E of 117.8 (about 31 on the listed shares). Revenue, EBIT, EV and free cash flow are the whole business, so
P/S, EV multiples and the FCF yield keep the full market cap (outside owners it leaves out are added: `outside_claim`). Dividends in the cash flow statement include the payments
to the outside owners at most of these companies (TKO, BX, VNOM) but not at all (IBKR); `payout_base` decides.
"""
import math

MIN_MINORITY = 0.10    # outside owners' part of total equity
MIN_GAP = 1.15         # all shares and units / listed shares
NO_EQUITY = 0.95       # above this the reported equity is not the listed shareholders' book value (XE: 0.3 million)
ISSUED = 1.1           # shares now / shares at the balance sheet
AGREE = 1.3            # listed shares against net income / EPS


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def minority(bal):
    """Outside owners' part of total equity (assets minus liabilities), or None."""
    a, l, e = (bal.get(k) for k in ('assets', 'liabilities', 'equity'))
    if not (_num(a) and _num(l) and _num(e)) or a - l <= 0:
        return None
    return (a - l - e) / (a - l)


def listed(info, bal, flows, count, close=None):
    """None when the market cap fits the figures as it is; else {'mcap': value of the listed shares in millions,
    'eps': whether net income / EPS confirms their count (False: no P/E), 'book': whether equity is usable for P/B}.

    count: newest balance-sheet share count in millions, on today's split basis. close: latest price, used when Yahoo's
    own price at the time of its market cap is not in the record."""
    mcap, now = info.get('marketCap'), info.get('sharesOutstanding')
    part = minority(bal)
    if not _num(mcap) or part is None or part < MIN_MINORITY or not _num(count) or count <= 0:
        return None
    price = info.get('currentPrice')
    if not _num(price) and _num(info.get('trailingPE')) and _num(info.get('trailingEps')):
        price = info['trailingPE'] * info['trailingEps']
    if not _num(price) or price <= 0:
        price = close
    if not _num(price) or price <= 0:
        return None
    options = [count] + ([now / 1e6] if _num(now) and now > 0 else [])
    ni, eps = flows.get('netIncome'), flows.get('eps')
    implied = ni / eps if _num(ni) and _num(eps) and eps and ni / eps > 0 else None
    # The balance sheet can hold a voting class without economic rights (HLNE), Yahoo's count only one of two real ones (NMRK).
    n = min(options, key=lambda x: abs(math.log(x / implied))) if implied else count
    if mcap / 1e6 / price < MIN_GAP * n:
        return None
    return {'mcap': price * n, 'eps': implied is None or abs(math.log(n / implied)) <= math.log(AGREE),
            'book': part < NO_EQUITY}


def outside_capital(bal):
    """Book value of the outside owners' part (millions), whole: the capital they put into the business. 0 when unknown or
    negative. Unlike `outside_claim` nothing is taken off, because a balance sheet counts no units twice."""
    if any(not _num(bal.get(k)) for k in ('assets', 'liabilities', 'equity')):
        return 0
    return round(max(0, bal['assets'] - bal['liabilities'] - bal['equity']), 1)


def outside_claim(info, bal, count, close, units, part=None):
    """Book value of the outside owners' part (millions) that enterprise value still has to add to the market cap.

    EBITDA is the whole business's, FCX's market cap covers its own holders only: 12.6 billion of outside owners was missing.
    units: the outside owners may hold units that Yahoo's market cap already counts as shares (Up-C, UPREIT: IBKR, BXP).
    Then the value of the shares the market cap holds beyond the balance sheet is taken off, so they are not counted
    twice; `part` (from `listed`) says it directly, also where the balance sheet counts class B shares (MWH). For other companies such a gap is an ordinary issue since the balance sheet. 0 when unknown or negative."""
    if any(not _num(bal.get(k)) for k in ('assets', 'liabilities', 'equity')):
        return 0
    claim = bal['assets'] - bal['liabilities'] - bal['equity']
    if part and _num(info.get('marketCap')):
        claim -= max(0, info['marketCap'] / 1e6 - part['mcap'])
    elif units:
        price, mcap = info.get('currentPrice') if _num(info.get('currentPrice')) else close, info.get('marketCap')
        if not (_num(price) and price > 0 and _num(mcap) and _num(count) and count > 0):
            return 0
        claim -= max(0, mcap / 1e6 - price * count)
    return round(max(0, claim), 1)


def payout_base(part, mcap, dividends, yahoo_yield):
    """Market value the paid dividends belong to: the listed shares' only when that yield is nearer to Yahoo's (percent)."""
    if not part or not _num(dividends) or dividends <= 0 or not _num(yahoo_yield) or yahoo_yield <= 0:
        return mcap
    return min((mcap, part['mcap']), key=lambda m: abs(math.log(dividends / m / (yahoo_yield / 100))))


def before_issue(info, count, diluted, close, equity=None, ratios=()):
    """Market value of the shares that existed at the last balance sheet, when many were issued since; else None.

    KMB paid for a merger with shares: 614 million now, 333 million on the last balance sheet. Its market cap is that of
    the merged company, the statements are those of the old one, so P/B read 21.5 instead of 11.7. Price times the
    statement's own count compares like with like. {'mcap': None}: the gap is large and nothing confirms that both
    counts have the same unit, so no multiple is given.

    diluted: diluted average of the same period, a check against counts in another unit (BRK.B in class A shares, GMAB
    whose ADR is a tenth of a share). When it is nearer to the count now, the balance-sheet count may be a stale repeat
    (SITM, PENG: the same count in two quarters while equity tripled); then Yahoo's book value per share must confirm it
    (equity: of that balance sheet, millions). ratios: splits recorded after the period; a gap of that size is the split."""
    mcap, now = info.get('marketCap'), info.get('sharesOutstanding')
    if not all(_num(x) and x > 0 for x in (mcap, now, count, close)):
        return None
    now = now / 1e6
    price = mcap / 1e6 / now
    if now < ISSUED * count or abs(math.log(price / close)) > math.log(1.25):     # no issue, or several share classes
        return None
    if any(abs(math.log(now / count / r)) < math.log(1.1) for r in ratios):
        return None
    if _num(diluted) and diluted > 0 and abs(math.log(diluted / now)) < abs(math.log(diluted / count)):
        pb = info.get('priceToBook')
        if not (_num(pb) and pb > 0 and _num(equity) and equity > 0) or abs(math.log(equity * pb / price / count)) > math.log(1.05):
            return None
    if _num(diluted) and diluted > 0:
        return {'mcap': price * count} if abs(math.log(diluted / count)) <= math.log(1.5) else None
    return {'mcap': price * count if now <= 2 * count else None}
