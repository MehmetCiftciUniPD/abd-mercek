"""Fundamental scorecard (data/scorecard.json) from fundamentals.json and prices.json.

Rules, as in the BIST project:
- A measure is computed only when every input exists; otherwise it is null.
- Piotroski F-Score compares the last two fiscal years. If any of its nine
  signals lacks inputs the score is null and `fParts` says how many were available.
- Altman Z (original, 1968) is for non-financial, non-real-estate members: the newest balance sheet,
  as for every other ratio, operating income and revenue of the same basis, today's market value.
  Greenblatt's rank, ROIC and net debt / EBITDA skip Financials too.
- Flows use the trailing twelve months (TTM) when all four quarters exist,
  otherwise the latest fiscal year (`basis`).
- Factor scores are percentile ranks (0-100) inside the S&P 500:
  value (earnings yield, FCF yield, book/price), quality (ROIC or ROE,
  gross margin, F-Score, low accruals), momentum (12-1 month return),
  low volatility. The composite is their average when all four exist. Each ratio is ranked among
  the same ratio only (pct_first). Banks, insurers and lenders: `lenders` in main().
"""
from datetime import date

import client_money
import common_profit
import discontinued
import listed_part
import oneoff
import preferred
import share_basis
import share_classes
import statistics

from common import load, now_iso, num, ratio, save, envelope

FIN = {'Financials'}
NO_ALTMAN = {'Financials', 'Real Estate', 'Utilities'}


def piotroski(a0, a1):
    def roa(a):
        return ratio(a.get('netIncome'), a.get('assets'))

    def lev(a):
        return ratio(a.get('longDebt') or 0 if a.get('longDebt') is None and a.get('debt') == 0 else a.get('longDebt'), a.get('assets'))

    def cr(a):
        return ratio(a.get('currentAssets'), a.get('currentLiabilities'))

    def gm(a):
        return ratio(a.get('grossProfit'), a.get('revenue'))

    def at(a):
        return ratio(a.get('revenue'), a.get('assets'))
    sig = {
        'roa': roa(a0) > 0 if roa(a0) is not None else None,
        'ocf': a0['ocf'] > 0 if num(a0.get('ocf')) else None,
        'droa': roa(a0) > roa(a1) if None not in (roa(a0), roa(a1)) else None,
        'accrual': a0['ocf'] > a0['netIncome'] if num(a0.get('ocf')) and num(a0.get('netIncome')) else None,
        'dlev': lev(a0) <= lev(a1) if None not in (lev(a0), lev(a1)) else None,
        'dcr': cr(a0) > cr(a1) if None not in (cr(a0), cr(a1)) else None,
        'nodil': a0['sharesOut'] <= a1['sharesOut'] * 1.005 if num(a0.get('sharesOut')) and num(a1.get('sharesOut')) else None,
        'dgm': gm(a0) > gm(a1) if None not in (gm(a0), gm(a1)) else None,
        'dat': at(a0) > at(a1) if None not in (at(a0), at(a1)) else None,
    }
    have = [v for v in sig.values() if v is not None]
    return (sum(have) if len(have) == 9 else None), len(have), {k: (None if v is None else int(v)) for k, v in sig.items()}


def altman(a, flows, ebit, mcap):
    """a: balance sheet; flows, ebit: a year's revenue and operating income. Until scorecard@18 all of it was the last fiscal
    year's, set against today's market value (MLM 4.0, with the assets of its 2026 purchase 1.9)."""
    need = [a.get(k) for k in ('currentAssets', 'currentLiabilities', 'retained', 'liabilities', 'assets')] + [ebit, flows.get('revenue')]
    if not all(num(x) for x in need) or not num(mcap) or a['assets'] <= 0 or a['liabilities'] <= 0:
        return None
    ta = a['assets']
    return round(1.2 * (a['currentAssets'] - a['currentLiabilities']) / ta + 1.4 * a['retained'] / ta + 3.3 * ebit / ta
                 + 0.6 * mcap / a['liabilities'] + 1.0 * flows['revenue'] / ta, 2)


def zone(z):
    """0 distress, 1 grey, 2 safe."""
    return None if z is None else (z >= 1.81) + (z > 2.99)


def cagr(annual, key, years=3):
    ps = sorted(annual, reverse=True)
    if len(ps) <= years:
        return None
    a, b = annual[ps[0]].get(key), annual[ps[years]].get(key)
    if not num(a) or not num(b) or a <= 0 or b <= 0:
        return None
    return round((a / b) ** (1 / years) - 1, 4)


def operating_profit(flows, cost=0):
    """(EBIT, EBITDA) of the business itself: operating income, and operating income plus depreciation.

    Yahoo's own EBIT and EBITDA rows also hold gains on investments, sales of assets and write-downs: Alphabet's EV/EBITDA
    read 10.8 (18.7 by Yahoo's ratio), General Mills' 65.9 (9.0). Of 805 companies with all rows, 258 were more than 15%
    from Yahoo's ratio with the EBITDA row and 158 are with this one (2026-12-25). Without the rows, Yahoo's figures.
    cost: charges Yahoo leaves out although they come back every quarter (oneoff.recurring; TRUP)."""
    op, dep = flows.get('operating'), flows.get('depreciation')
    op = round(op - cost, 1) if num(op) else op
    ebit = op if num(op) else flows.get('ebit')
    return ebit, round(op + dep, 1) if num(op) and num(dep) else flows.get('ebitda')


def pct_ranks(values, higher_better=True, digits=None):
    """Percentile 0-100; equal values share the middle of their places. Until scorecard@22 they took them in the list's
    order (the S&P 500's is by company name): among 120 companies with an F-Score of 6 the last stood 29 points above the first."""
    items = [(k, v) for k, v in values.items() if num(v)]
    items.sort(key=lambda x: x[1], reverse=not higher_better)
    n = len(items)
    first, last = {}, {}
    for i, (_, v) in enumerate(items):
        first.setdefault(v, i)
        last[v] = i
    return {k: round(100 * (first[v] + last[v]) / 2 / (n - 1), digits) if n > 1 else 50 for k, v in items}


def pct_first(first, second):
    """Percentiles of the first measure; a company without it takes its percentile in the second one, among everybody who has
    the second. Until scorecard@19 both stood in one list: a bank's profit over market value against others' operating profit
    over enterprise value, and its ROE against their ROIC."""
    return {**pct_ranks(second), **pct_ranks(first)}


def roe_swing(rec, years=4):
    """Standard deviation of the return on equity over the last fiscal years; None unless all of them have a profit figure and
    positive common equity (preferred.py)."""
    annual = rec['annual']
    last = sorted(annual, reverse=True)[:years]
    rows = [ratio(annual[p].get('netIncome'), preferred.common(rec, p, annual[p].get('equity'))) for p in last]
    return statistics.pstdev(rows) if len(rows) == years and None not in rows else None


def blanked(rec):
    """The company has a gross profit, only its trailing one was left out (VCTR; year_quarter.py): no lender."""
    odd = rec.get('yearQuarter') or {}
    return bool(odd.get('gross') or odd.get('mixed') or 'grossProfit' in odd.get('whole', []))


def r(v, d=4):
    return round(v, d) + 0.0 if num(v) else None   # + 0.0: no dividend is 0, never "-0.0"


# An enterprise value below this part of the owners' value is no denominator: the company is mostly net cash and EBIT / EV
# jumps with every price move (GPCR: 13%, showed -196%). The same floor as the BIST site.
MIN_EV_SHARE = 0.25

# Likewise for ROIC: debt and equity less cash, when almost all of it is cash. BCRX showed 2,666% (12 million of capital) and
# led the Greenblatt list, COAG -78,921%.
MIN_CAPITAL_SHARE = 0.10

# Ratios of the companies with one of these marks changed until then (P/E, P/B, ROE; opEbitda: EV/EBITDA, ROIC and others).
BASIS_MARKS = {**dict.fromkeys(('preferredShare', 'discontinued', 'listedMcap', 'priorMcap'), '2026-12-25T07:00:00+00:00'),
               'opEbitda': '2026-12-25T13:30:00+00:00', 'otherClaims': '2026-12-25T14:30:00+00:00', 'outsideCapital': '2026-12-26T01:32:00+00:00',
               **dict.fromkeys(('discontinuedCash', 'fcfUnclear'), '2026-12-26T15:50:00+00:00'), 'clientMoney': '2026-12-26T18:45:00+00:00',
               **dict.fromkeys(('debtUnknown', 'equityRepaired', 'quarterDerived'), '2026-12-27T00:26:00+00:00'), 'newerQuarter': '2026-12-27T00:34:00+00:00', **dict.fromkeys(('thinCapital', 'fleetSales'), '2026-12-27T00:50:00+00:00'),
               'altmanYear': '2026-12-27T16:00:00+00:00', **dict.fromkeys(('payoutOther', 'payoutMixed', 'divRegular', 'yearQuarter'), '2026-12-29T00:00:00+00:00'), 'classCount': '2026-12-29T05:00:00+00:00'}   # a tax gain in `oneoff` changes no ratio


PAYS_WITHIN = 400   # days: a yearly payer's last ex-dividend day, with some slack


def pays_common(rec, as_of):
    """Whether the common share went ex-dividend in the last year. Yahoo's cash row also counts what preferred shares and the
    partners of an operating company got: MSTR showed 4.3%, BHF 6.3%, YSWY 39% without ever paying its common holders."""
    day = rec.get('exDividendDate')
    return bool(day) and (date.fromisoformat(as_of) - date.fromisoformat(day)).days <= PAYS_WITHIN


def common_rate(cash_yield, yahoo_percent, preferred_equity):
    """Yahoo's yield of the common share where the cash row clearly holds preferred dividends too (OXY 3.2% against 2.1%);
    None where the row is right. Without preferred shares a gap is a special dividend (WRB, CME) and the cash stands."""
    if not preferred_equity or not num(cash_yield) or not num(yahoo_percent) or yahoo_percent <= 0:
        return None
    rate = yahoo_percent / 100
    return rate if cash_yield > 1.25 * rate and cash_yield - rate > 0.005 else None


def special_part(rate, yahoo_percent):
    """Yahoo's yield of the regular payments where the year's payments hold a special one (COST 30 dollars, WRB); else None."""
    regular = (yahoo_percent or 0) / 100
    return regular if num(rate) and rate - regular > 0.005 and rate > 1.4 * regular else None


def returned(flows, periods):
    """Dividends plus buybacks of the year. Yahoo leaves a row out both where nothing was paid and where it lacks the figure:
    a row that some of these periods have and the year's total lacks is unknown (None), one that none has counts as nothing."""
    total, seen = 0, False
    for k in ('dividends', 'buybacks'):
        if num(flows.get(k)):
            total, seen = total - flows[k], True
        elif any(num(p.get(k)) and p[k] for p in periods):
            return None
    return total if seen else None


def older_basis(rec, written):
    """Whether a text written at `written` (ISO, UTC) quotes ratios of this record that were computed another way."""
    return bool(rec) and any(k in rec and written < day for k, day in BASIS_MARKS.items())


def main():
    uni = {m['symbol']: m for m in load('universe.json')['members']}
    fund = load('fundamentals.json')['companies']
    prices = load('prices.json')['companies']
    classes = {s: g for g in share_classes.groups(uni.values(), fund) for s in g}
    twin = share_classes.secondary(uni.values(), fund, prices)
    out, profit_yield = {}, {}   # profit_yield: also of a loss, which has no P/E
    for sym, m in uni.items():
        f, p = fund.get(sym), prices.get(sym, {})
        if not f or not f.get('annual'):
            continue
        info = f.get('info', {})
        ps = sorted(f['annual'], reverse=True)
        a0 = f['annual'][ps[0]]
        a1 = f['annual'][ps[1]] if len(ps) > 1 else None
        t = f.get('ttm') or {}
        odd = f.get('yearQuarter') or {}      # year_quarter.py: the trailing year may have no revenue; the last fiscal year is of another business
        flows = t if num(t.get('netIncome')) and (num(t.get('revenue')) or odd.get('mixed') or odd.get('whole')) else a0
        # The newest balance sheet, also when the flows are annual (no four quarters in a row): TOP, DLR, TOWN.
        sheets = {**f['annual'], **{q: v for q, v in (f.get('quarterly') or {}).items() if num(v.get('assets')) and num(v.get('equity'))}}
        period = t['end'] if num(t.get('assets')) else max(q for q in sheets if q >= ps[0])
        bal = t if num(t.get('assets')) else sheets[period]
        customers = m['sector'] not in FIN and client_money.holds(flows, bal)
        if customers:   # no ratio from cash that is mostly the customers' (client_money.py)
            trailing = flows is t
            f, bal = client_money.strip(f), client_money.bare(bal)
            a0, a1, t = f['annual'][ps[0]], f['annual'][ps[1]] if len(ps) > 1 else None, f.get('ttm') or {}
            flows = t if trailing else a0
        same = bal if flows is t else a0   # returns: a year's profit over that year's capital, not over a later, larger one
        # P/B and ROE are the common shareholders' (preferred.py); debt ratios and ROIC keep total equity.
        book = preferred.common(f, period, bal.get('equity'))
        book_same = preferred.common(f, period if flows is t else ps[0], same.get('equity'))
        basis = 'TTM ' + t['end'] if flows is t else 'FY ' + ps[0]
        fx_ok = (f.get('currency') or 'USD') == 'USD'
        mcap = info.get('marketCap') / 1e6 if num(info.get('marketCap')) and fx_ok else None
        sector = m['sector']
        fin = sector in FIN
        against = common_profit.eps_against(f)   # EPS that contradicts its period's loss
        wrong_eps = common_profit.ttm_eps_wrong(f) if flows is t else ps[0] in against.get('annual', [])
        fixed = share_classes.class_cap(sym, classes.get(sym, []), fund, prices, share_basis.newest_count(f)) if fx_ok else None
        if fixed:   # Yahoo's value of this class rests on a wrong share count (FOXA)
            mcap, info = fixed, {**info, 'marketCap': fixed * 1e6}
        whole = mcap   # shown on the page; the multiples below may need another base (listed_part.py)
        part = listed_part.listed(info, bal, {**flows, 'eps': None} if wrong_eps else flows, share_basis.newest_count(f), p.get('close')) if num(mcap) else None
        prior = None if part or not num(mcap) else listed_part.before_issue(info, share_basis.count_at(f, period), bal.get('shares'), p.get('close'),
                                                                                      book, [x for d, x in f.get('splits') or [] if d > period])
        if prior:
            mcap = prior['mcap']
        # Others with a claim on the business whose whole EBITDA is counted: preferred shares, outside owners of subsidiaries.
        outside = (listed_part.outside_claim(info, bal, share_basis.count_at(f, period), p.get('close'),
                                             sector == 'Real Estate', part) if num(mcap) else 0)
        claims = preferred.of(f, period) + outside
        ev = mcap + bal['debt'] - bal['cash'] + claims if num(mcap) and num(bal.get('debt')) and num(bal.get('cash')) else None
        running = f['recurring']['cost'] if flows is t and (f.get('recurring') or {}).get('end') == t['end'] else 0
        ebit, ebitda = operating_profit(flows, running)
        tax_rate = ratio(flows.get('tax'), flows.get('pretax'))
        tax_rate = min(max(tax_rate, 0), 0.35) if tax_rate is not None else 0.21
        # Operating profit is the whole business's, so the capital is too, outside owners' part included (FCX 17% to 12%).
        invested = same['debt'] + same['equity'] + listed_part.outside_capital(same) - same['cash'] if all(num(same.get(k)) for k in ('debt', 'equity', 'cash')) else None
        thin = num(invested) and 0 < invested < MIN_CAPITAL_SHARE * (invested + same['cash'])
        # P/E and P/B compare with figures of the listed shareholders only (listed_part.py).
        own = part['mcap'] if part else mcap
        quarters = [f['quarterly'][q] for q in sorted(f['quarterly'], reverse=True)[:4]] if flows is t else []
        # What a share paid in the last year over its price (prices.paid_per_share): the cash row also holds the preferred and
        # outside holders' part, lacks quarters (GM, DIS), belongs to fewer shares after a merger (VMRK) and misses waived
        # dividends (TFSL 1.5% against 8.6%).
        per_share = ratio(p.get('dps'), p.get('close'))
        if per_share and not pays_common(f, now_iso()[:10]):
            per_share = None      # Yahoo's summary knows no such payment (SUPN: 8.13 dollars out of a merger, to the cent the price's fall)
        paying = any(num(x.get('dividends')) and x['dividends'] < 0 for x in [flows, *quarters])
        other = paying and (per_share == 0 if num(per_share) else num(flows.get('dividends')) and flows['dividends'] < 0 and not pays_common(f, now_iso()[:10]))
        common = {**flows, 'dividends': 0} if other else flows      # the common holders' part: what others got is not theirs
        paid = listed_part.payout_base(part, mcap, -(flows.get('dividends') or 0), info.get('dividendYield'))
        rate = None if other or num(per_share) else common_rate(ratio(-(flows.get('dividends') or 0), paid), info.get('dividendYield'), preferred.of(f, period) if num(paid) and preferred.of(f, period) > 0.01 * paid else 0)   # VCTR: 0.2 million
        if rate:
            common = {**flows, 'dividends': -rate * paid}
        elif num(per_share) and per_share > 0 and num(paid):
            common = {**flows, 'dividends': -per_share * paid}
        special = special_part(per_share, info.get('dividendYield')) if num(paid) and not other else None
        # P/E on the profit of the business that stays (discontinued.py).
        sold = discontinued.of(f, None if flows is t else ps[0])
        stays = discontinued.continuing(flows.get('netIncome'), sold, bal,
                                        ratio(own, info.get('trailingPE')) if num(info.get('trailingPE')) else None)
        # A reported quarter Yahoo's tables lack: its profit is in the P/E, nothing else (newer_quarter.py).
        newer = f.get('newerQuarter') or {}
        if num(newer.get('ttmNetIncome')) and not sold and not part and not prior and fx_ok:
            stays = newer['ttmNetIncome']
        else:
            newer = {k: v for k, v in newer.items() if k == 'end'}
        fcf, sold_cash, undivided = discontinued.free_cash(f, flows, None if flows is t else ps[0])
        # Cars and machines bought to be sold again (resale.py): the sales count too.
        fleet = f['resale']['sold'] if flows is t and num(fcf) and (f.get('resale') or {}).get('end') == t['end'] else 0
        fcf = round(fcf + fleet, 1) if fleet else fcf
        rec = {'basis': basis, 'balance': period, 'currency': f.get('currency'),
               'grossMargin': r(ratio(flows.get('grossProfit'), flows.get('revenue'))),
               'opMargin': r(ratio(flows.get('operating'), flows.get('revenue'))),
               'netMargin': r(ratio(flows.get('netIncome'), flows.get('revenue'))),
               'roe': r(ratio(flows.get('netIncome'), book_same)),
               'roa': r(ratio(flows.get('netIncome'), same.get('assets'))),
               'roic': None if fin or not num(ebit) or not num(invested) or invested <= 0 or thin else r(ebit * (1 - tax_rate) / invested),
               'debtEquity': r(ratio(bal.get('debt'), bal.get('equity')), 2),
               'netDebtEbitda': None if fin or not num(ebitda) or ebitda <= 0 or not num(bal.get('debt')) or not num(bal.get('cash')) else r((bal['debt'] - bal['cash']) / ebitda, 2),
               'interestCover': None if fin or not num(ebit) or not num(flows.get('interest')) or flows['interest'] <= 0 else r(ebit / flows['interest'], 1),
               'currentRatio': None if fin else r(ratio(bal.get('currentAssets'), bal.get('currentLiabilities')), 2),
               'accruals': r(ratio((flows['netIncome'] - flows['ocf']) if num(flows.get('netIncome')) and num(flows.get('ocf')) else None, same.get('assets'))),
               'fcfMargin': r(ratio(fcf, flows.get('revenue'))),
               'pe': r(ratio(own, stays), 1) if num(stays) and stays > 0 and (not part or part['eps']) else None,
               'pb': r(ratio(own, book), 2) if not part or part['book'] else None,
               'ps': r(ratio(mcap, flows.get('revenue')), 2),
               'evEbitda': None if fin or not num(ev) or not num(ebitda) or ebitda <= 0 else r(ev / ebitda, 1),
               'earningsYield': None if fin or not num(ev) or not num(mcap) or ev < MIN_EV_SHARE * (mcap + outside) or not num(ebit) else r(ebit / ev),
               # Also the whole business's cash: over everyone who owns it (CHTR 12.5% to 10.1%).
               'fcfYield': r(ratio(fcf, mcap + outside if num(mcap) else None)) if not fin else None,
               'divYield': None if other else r(ratio(-common['dividends'] if num(common.get('dividends')) else None, paid)),
               'shareholderYield': r(ratio(returned(common, quarters), paid)),
               'revCagr3': cagr(f['annual'], 'revenue'), 'epsCagr3': None if share_basis.eps_twice(f).get('annual') or {ps[0], ps[min(3, len(ps) - 1)]} & set(against.get('annual', [])) else cagr(f['annual'], 'eps'),
               'mcap': r(whole, 0), 'ev': r(ev, 0)}
        if other:
            rec['payoutOther'] = True
        if rate:
            rec['payoutMixed'] = True
        if special is not None:
            rec['divRegular'] = r(special)
        changed = [c.get(period, []) for c in (f.get('sheetFixed') or {}).values()]   # balance_rows.py; said on the page
        if any('debt' in c for c in changed):
            rec['debtUnknown'] = True
        if any('equity' in c for c in changed):
            rec['equityRepaired'] = True
        if flows is t and f.get('derivedQuarter'):
            rec['quarterDerived'] = True      # until 2026-12-27 on the last fiscal year (missing_quarter.py)
        if flows is t and odd:
            rec['yearQuarter'] = 'mixed' if odd.get('mixed') else 'sold' if odd.get('gross') and odd.get('operating') else 'gross' if odd.get('gross') else 'operating' if odd.get('operating') else 'whole'
        if thin and num(ebit) and not fin:
            rec['thinCapital'] = r(invested, 1)   # said on the page
        if newer:
            rec['newerQuarter'] = newer      # said on the page
        if customers:
            rec['clientMoney'] = True   # said on the page
        if num(rec['evEbitda']) and ev > 0 and claims > 0.02 * ev:
            rec['otherClaims'] = r(claims, 0)   # said on the page
        if num(rec['roic']) and listed_part.outside_capital(same) > 0.05 * invested:
            rec['outsideCapital'] = listed_part.outside_capital(same)   # said on the page
        if sold and fx_ok and stays != flows.get('netIncome'):
            rec['discontinued'] = sold
            # Said on the page beside the ROE of the reported profit (TRS 63% with the sale, 7.5% without it).
            rec['roeContinuing'] = r(ratio(stays, book_same))
        if num(rec['fcfYield']) and (undivided >= 0.02 * abs(fcf) > 0 or abs(sold) >= 100 and not sold_cash):
            rec['soldCashInside'] = True          # said on the page
        if num(rec['fcfYield']) and sold_cash and abs(sold_cash) >= 0.02 * abs(fcf):
            rec['discontinuedCash'] = sold_cash   # said on the page
        if num(rec['fcfYield']) and fleet:
            rec['fleetSales'] = fleet             # said on the page
        if num(flows.get('fcf')) and fcf is None and not fin and num(mcap):
            rec['fcfUnclear'] = True              # said on the page
        fresh = num(newer.get('ttmNetIncome'))   # the P/E's year is then the newest quarter and three of the table
        signs = (oneoff.signs(oneoff.with_quarter(f, newer) if fresh else f, stays, bal, None if flows is t or fresh else ps[0], flows, fresh)
                 if num(rec['pe']) else {})
        if signs:
            rec['oneoff'] = {**signs, 'profit': stays, **({'pe': r(own / signs['normal'], 1)} if signs.get('normal', 0) > 0 else {})}
        if num(bal.get('equity')) and bal['equity'] > 0 and book < 0.99 * bal['equity']:
            rec['preferredShare'] = r(1 - book / bal['equity'])
        if not fin and num(ebitda) and any(num(a) and num(b) and abs(a - b) > 0.1 * abs(b) for a, b in ((ebitda, flows.get('ebitda')), (ebit, flows.get('ebit')))):
            rec['opEbitda'] = ebitda     # said on the page: the table shows Yahoo's row
        if prior:
            rec['priorMcap'] = r(mcap, 0)   # null: no multiples
        profit_yield[sym] = ratio(stays, own) if not part or part['eps'] else None
        if part:
            rec['listedMcap'] = r(own, 0)
        if a1:
            fixes = share_basis.aligned(f)   # a split between the two years is not a share issue
            score, parts, sig = piotroski(*(share_basis.with_aligned(f, 'annual', p, fixes) for p in ps[:2]))
            rec.update({'fScore': score, 'fParts': parts, 'fSignals': sig})
        if fixed:
            rec['classCount'] = True
        rec['altmanZ'] = None if sector in NO_ALTMAN or customers else altman(bal, flows, ebit, mcap)
        yearly = altman(a0, a0, operating_profit(a0)[0], mcap) if num(rec['altmanZ']) else None
        if num(yearly) and zone(yearly) != zone(rec['altmanZ']):
            rec['altmanYear'] = yearly   # said on the page: another zone with the last fiscal year's figures
        if num(p.get('y1')) and num(p.get('m1')):
            rec['mom12_1'] = r((1 + p['y1']) / (1 + p['m1']) - 1)
        tgt, close = info.get('targetMeanPrice'), p.get('close')
        rec['targetUpside'] = r(tgt / close - 1) if num(tgt) and num(close) and close > 0 else None   # both in the share's own dollars, also for a foreign reporter
        out[sym] = rec
    # Sector medians and relative multiples.
    by_sector = {}
    for sym, rec in out.items():
        if sym not in twin:   # a company with two classes counts once
            by_sector.setdefault(uni[sym]['sector'], []).append(rec)
    medians = {}
    for sec, recs in by_sector.items():
        medians[sec] = {}
        for k in ('pe', 'evEbitda', 'pb', 'fcfYield', 'roic', 'roe', 'opMargin', 'revCagr3'):
            vals = [x[k] for x in recs if num(x.get(k))]
            medians[sec][k] = round(statistics.median(vals), 4) if len(vals) >= 5 else None
    for sym, rec in out.items():
        med = medians.get(uni[sym]['sector'], {})
        rec['peVsSector'] = r(rec['pe'] / med['pe'] - 1) if num(rec.get('pe')) and num(med.get('pe')) else None
        rec['evEbitdaVsSector'] = r(rec['evEbitda'] / med['evEbitda'] - 1) if num(rec.get('evEbitda')) and num(med.get('evEbitda')) else None
    # Greenblatt magic formula among non-financials with positive EBIT.
    eligible = {s: x for s, x in out.items() if uni[s]['sector'] not in FIN and num(x.get('earningsYield')) and num(x.get('roic'))
                and x['earningsYield'] > 0}
    # Not rounded: in whole points 359 of 409 companies shared their sum with another. The cheaper one goes first on a tie.
    ey = pct_ranks({s: x['earningsYield'] for s, x in eligible.items()}, digits=12)
    rc = pct_ranks({s: x['roic'] for s, x in eligible.items()}, digits=12)
    order = sorted(eligible, key=lambda s: (-round(ey[s] + rc[s], 6), -eligible[s]['earningsYield'], s))
    for i, s in enumerate(order, 1):
        out[s]['greenblatt'] = i
    # Factor percentiles.
    def avg(vals):
        vals = [v for v in vals if v is not None]
        return round(sum(vals) / len(vals)) if vals else None
    bp = {s: (1 / x['pb'] if num(x.get('pb')) and x['pb'] > 0 else None) for s, x in out.items()}
    ranks = {'ey': pct_first({s: x.get('earningsYield') for s, x in out.items()}, profit_yield), 'fcf': pct_ranks({s: x.get('fcfYield') for s, x in out.items()}), 'bp': pct_ranks(bp),
             'roic': pct_first({s: x.get('roic') for s, x in out.items()}, {s: x.get('roe') for s, x in out.items()}),
             'gm': pct_ranks({s: x.get('grossMargin') for s, x in out.items()}),
             'f': pct_ranks({s: x.get('fScore') for s, x in out.items()}),
             'acc': pct_ranks({s: x.get('accruals') for s, x in out.items()}, higher_better=False),
             'mom': pct_ranks({s: x.get('mom12_1') for s, x in out.items()}),
             'vol': pct_ranks({s: prices.get(s, {}).get('vol') for s in out}, higher_better=False)}
    # Banks, insurers and lenders have no gross profit, no F-Score, and their operating cash flow is deposits and trading:
    # return on equity (among everybody), return on assets (among themselves) and how steady the return on equity is.
    # In the list's order (not a set): equal values then rank the same in every run. A closed-end fund is no lender (QQQX, CSQ).
    lenders = dict.fromkeys(s for s, x in out.items() if uni[s]['sector'] in FIN and not num(x.get('grossMargin'))
                            and not blanked(fund[s])
                            and not (fund[s].get('info', {}).get('longName') or '').endswith(' Fund'))
    ranks['roe'] = pct_ranks({s: x.get('roe') for s, x in out.items()})
    ranks['roa'] = pct_ranks({s: out[s].get('roa') for s in lenders})
    ranks['steady'] = pct_ranks({s: roe_swing(fund[s]) for s in out}, higher_better=False)
    for s, x in out.items():
        g = lambda k: ranks[k].get(s)
        x['value'] = avg([g('ey'), g('fcf'), g('bp')]) if sum(v is not None for v in (g('ey'), g('fcf'), g('bp'))) >= 2 else None
        x['quality'] = avg([g('roic'), g('gm'), g('f'), g('acc')]) if sum(v is not None for v in (g('roic'), g('gm'), g('f'), g('acc'))) >= 3 else None
        if s in lenders:
            parts = [g('roe'), g('roa'), g('steady')]
            x['quality'] = avg(parts) if None not in parts else None
            x['lenderQuality'] = True   # said on the page
        x['momentum'] = g('mom')
        x['lowVol'] = g('vol')
    # In the composite their value and quality are the rank among themselves: with book value and a calm price they filled 25 of
    # the first 30 places on Nasdaq otherwise. The BIST site's sector score does the same.
    peers = {k: pct_ranks({s: out[s][k] for s in lenders}) for k in ('value', 'quality')}
    for s, x in out.items():
        own = (lambda k: peers[k].get(s)) if s in lenders else x.get
        parts = [own('value'), own('quality'), x['momentum'], x['lowVol']]
        x['composite'] = round(sum(parts) / 4) if all(v is not None for v in parts) else None
    save('scorecard.json', {**envelope(as_of=now_iso()[:10], sources=['fundamentals.json (Yahoo)', 'prices.json', 'risk.json'],
                                       coverage={'companies': len(out), 'composite': sum(1 for x in out.values() if x['composite'] is not None)},
                                       methodology='scorecard@26', limitations=['Bugünkü kesit; geçmişe dönük sınanmaz. Eksik girdi skorsuz bırakılır.']),
                            'generated': now_iso(), 'companies': out, 'sectorMedians': medians,
                            'greenblattCount': len(order)})
    print(f'{len(out)} scored; Greenblatt {len(order)}; composite {sum(1 for x in out.values() if x["composite"] is not None)}')


if __name__ == '__main__':
    main()
