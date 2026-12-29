"""Financial statements, valuation and analyst fields from Yahoo Finance via yfinance.

Raw responses are cached per symbol under .cache/fund/ and reused for
--max-age days, so an interrupted run resumes. Writes data/fundamentals.json:
four fiscal years of annual statements, the last five quarters, a trailing
twelve-month (TTM) column built only when all four quarters exist, Yahoo's
valuation and analyst fields, the next earnings date and recent rating changes.

Amounts are in millions of the reporting currency (`currency`). Missing rows
stay null; nothing is estimated. Every period also goes to the append-only version
store (vintages.py, statement-vintages.json), which keeps restatements and periods
Yahoo no longer returns.

Two figures have a defined fallback when Yahoo leaves out the row (from 2026-12-05 its timeseries API stopped
returning Total Revenue, EBITDA, EPS and average shares for every symbol):
- revenue: Total Revenue, else Gross Profit + Cost Of Revenue (Yahoo's own sum: 1678 of 1685 S&P periods
  matched to 0.1 million), else Operating Revenue for financial companies (Yahoo's own sector, info.sector, the
  one this was measured on: 180 of 180 matched). For other companies Operating Revenue can be a different line (22 of
  34 matched), so it is used only for a company whose Operating Revenue equalled the stored Total Revenue in every
  earlier period where both exist, at least two of them (operating_revenue(); listed under `basis`). A period the
  version store already holds keeps the revenue Yahoo gave for it earlier (`held`, as for EPS below);
- ebitda: EBITDA, else EBIT + Reconciled Depreciation (10178 of 10340 stored periods matched), and only where Yahoo
  shows Normalized EBITDA, i.e. where it reports an EBITDA at all. Normalized EBITDA itself excludes unusual items
  and is not used.
yfinance 1.9.0 (2026-12) returns these rows again; an older version does not, and reprocessing its responses would put the
fallback figure over Yahoo's own (ACGL 19,294 instead of 19,929). requirements.txt therefore asks for 1.9.0.
EPS and diluted shares have no such sum: a period the version store already holds keeps the figure Yahoo gave for
it earlier (listed under `held` with the day it was seen, see hold()); a new period without the row stays null.
The same holding applies to revenue (2026-12-09: 13 Nasdaq companies without gross profit, such as BEAM and CLDX, had
lost it).
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import pandas as pd
import yfinance as yf

from common import CACHE, clean, load, now_iso, save, envelope
import balance_rows
import common_profit
import discontinued
import missing_quarter
import newer_quarter
import oneoff
import parent_equity
import preferred
import resale
import vintages
import year_quarter

ROWS = {
    'revenue': ['Total Revenue'], 'grossProfit': ['Gross Profit'],
    'operating': ['Operating Income'], 'ebit': ['EBIT'], 'ebitda': ['EBITDA'],
    'interest': ['Interest Expense'], 'pretax': ['Pretax Income'], 'tax': ['Tax Provision'],
    'netIncome': ['Net Income Common Stockholders', 'Net Income'], 'eps': ['Diluted EPS'],
    'shares': ['Diluted Average Shares'], 'depreciation': ['Reconciled Depreciation'],
    'assets': ['Total Assets'], 'currentAssets': ['Current Assets'], 'currentLiabilities': ['Current Liabilities'],
    'liabilities': ['Total Liabilities Net Minority Interest'], 'equity': ['Stockholders Equity'],
    'retained': ['Retained Earnings'], 'debt': ['Total Debt'], 'longDebt': ['Long Term Debt'],
    'cash': ['Cash Cash Equivalents And Short Term Investments', 'Cash And Cash Equivalents'],
    'sharesOut': ['Ordinary Shares Number', 'Share Issued'],
    'ocf': ['Operating Cash Flow'], 'capex': ['Capital Expenditure'], 'fcf': ['Free Cash Flow'],
    'dividends': ['Cash Dividends Paid'], 'buybacks': ['Repurchase Of Capital Stock'], 'sbc': ['Stock Based Compensation'],
}
PER_SHARE = {'eps'}
COUNTS = {'shares', 'sharesOut'}
FLOWS = {'revenue', 'grossProfit', 'operating', 'ebit', 'ebitda', 'interest', 'pretax', 'tax', 'netIncome', 'eps',
         'depreciation', 'ocf', 'capex', 'fcf', 'dividends', 'buybacks', 'sbc'}
INFO = ['longName', 'sector', 'industry', 'country', 'website', 'fullTimeEmployees', 'currency', 'financialCurrency',
        'marketCap', 'currentPrice', 'enterpriseValue', 'trailingPE', 'forwardPE', 'pegRatio', 'trailingPegRatio', 'priceToBook',
        'priceToSalesTrailing12Months', 'enterpriseToEbitda', 'enterpriseToRevenue', 'dividendYield', 'payoutRatio',
        'trailingEps', 'forwardEps', 'returnOnEquity', 'returnOnAssets', 'profitMargins', 'operatingMargins',
        'grossMargins', 'revenueGrowth', 'earningsGrowth', 'targetMeanPrice', 'targetMedianPrice', 'targetHighPrice',
        'targetLowPrice', 'numberOfAnalystOpinions', 'recommendationKey', 'recommendationMean', 'shortPercentOfFloat',
        'shortRatio', 'heldPercentInstitutions', 'heldPercentInsiders', 'sharesOutstanding', 'floatShares']


def frame(df):
    """{period: {label: value}} from a yfinance statement frame (columns are period ends)."""
    if df is None or df.empty:
        return {}
    out = {}
    for col in df.columns:
        key = pd.Timestamp(col).date().isoformat()
        out[key] = {str(i): clean(v) for i, v in df[col].items() if clean(v) is not None}
    return out


def fetch(sym):
    t = yf.Ticker(sym)
    raw = {'fetched': now_iso(), 'info': {}, 'annual': {}, 'quarterly': {}}
    info = t.info or {}
    if not info.get('marketCap') and not info.get('longName'):
        # Throttled requests come back empty instead of failing; never let them replace good data.
        raise RuntimeError('Yahoo info boş döndü (büyük olasılıkla istek sınırı)')
    raw['info'] = {k: info.get(k) for k in INFO + ['longBusinessSummary', 'earningsTimestamp', 'exDividendDate', 'mostRecentQuarter', 'netIncomeToCommon']}
    for kind, stmts in (('annual', (t.income_stmt, t.balance_sheet, t.cashflow)),
                        ('quarterly', (t.quarterly_income_stmt, t.quarterly_balance_sheet, t.quarterly_cashflow))):
        merged = {}
        for st in stmts:
            for p, rows in frame(st).items():
                merged.setdefault(p, {}).update(rows)
        raw[kind] = merged
    if not raw['annual']:
        raise RuntimeError('Yahoo mali tablo döndürmedi')
    if missing_quarter.gap(raw['quarterly']):   # a quarter left out: Yahoo's trailing year has it (two more requests)
        try:
            parts = {k: frame(st) for k, st in (('income', t.ttm_income_stmt), ('cash', t.ttm_cashflow))}
            end = max(p for part in parts.values() for p in part)
            raw['trailing'] = {'end': end, **{k: part.get(end) for k, part in parts.items()}}
        except Exception:
            pass
    try:
        cal = t.calendar or {}
        ed = cal.get('Earnings Date') or []
        raw['nextEarnings'] = [d.isoformat() for d in ed][:2]
        raw['epsEstimate'] = clean(cal.get('Earnings Average'))
        raw['revenueEstimate'] = clean(cal.get('Revenue Average'))
    except Exception:
        pass
    try:      # share_basis.py: balance-sheet share counts are not restated for them
        since = f'{datetime.now(timezone.utc).year - 6}-01-01'
        raw['splits'] = [[pd.Timestamp(d).date().isoformat(), round(float(r), 6)] for d, r in t.splits.items()
                         if r > 0 and pd.Timestamp(d).date().isoformat() >= since]
    except Exception:
        pass
    try:
        ud = t.upgrades_downgrades
        if ud is not None and not ud.empty:
            ud = ud.sort_index(ascending=False).head(10)
            raw['ratings'] = [{'d': pd.Timestamp(i).date().isoformat(), 'firm': r.get('Firm'), 'to': r.get('ToGrade'),
                               'from': r.get('FromGrade') or None, 'action': r.get('Action'),
                               'pt': clean(r.get('currentPriceTarget')) or None, 'ptPrev': clean(r.get('priorPriceTarget')) or None}
                              for i, r in ud.iterrows()]
    except Exception:
        pass
    return raw


def pick(rows, key):
    for label in ROWS[key]:
        if label in rows:
            return rows[label]
    return None


METHOD = 'fundamentals@4'   # @4 (2026-12-26): parent's equity where Yahoo's row is 0 (not a restatement); @3 (2026-12-09): revenue held from the store; Operating Revenue checked per company
FINANCIAL = 'Financial Services'


def derived(rows, key, financial):
    """Raw value of revenue or EBITDA from the rows Yahoo adds up, when its own row is missing (see the docstring)."""
    def both(a, b):
        return rows[a] + rows[b] if rows.get(a) is not None and rows.get(b) is not None else None
    if key == 'revenue':
        total = both('Gross Profit', 'Cost Of Revenue')
        return total if total is not None or not financial else rows.get('Operating Revenue')
    if key == 'ebitda' and rows.get('Normalized EBITDA') is not None:
        return both('EBIT', 'Reconciled Depreciation')
    return None


def scale(key, v):
    if v is None:
        return None
    if key in PER_SHARE:
        return round(v, 3)
    return round(v / 1e6, 2 if key in COUNTS else 1)


def trailing(quarterly):
    """TTM column: flows summed over the last four quarters (only when all four exist, within 300 days), stocks from
    the latest quarter."""
    qs = sorted(quarterly, reverse=True)[:4]
    if len(qs) < 4 or (datetime.fromisoformat(qs[0]) - datetime.fromisoformat(qs[3])).days >= 300:
        return None
    ttm = {'end': qs[0]}
    for k in ROWS:
        if k in FLOWS:
            vals = [quarterly[q].get(k) for q in qs]
            ttm[k] = round(sum(vals), 3 if k in PER_SHARE else 1) if all(v is not None for v in vals) else None
        else:
            ttm[k] = quarterly[qs[0]].get(k)
    return ttm


# Rows Yahoo stopped returning on 2026-12-05 that no sum can rebuild. A period the version store already holds keeps
# the figure Yahoo gave for that same period earlier; the record lists them under `held` with the day they were seen.
HELD = ('eps', 'shares', 'revenue')
# Revenue comes only from versions seen before Yahoo dropped Total Revenue: what was stored from 2026-12-05 on is another
# line for some companies (vintages.py limitations), or a value filled by operating_revenue() below.
TOTAL_GONE = '2026-12-05'
# Operating Revenue of a non-financial company is used for a period without any other revenue row only when, for
# that company, it equalled the stored Total Revenue in at least CHECKED_MIN periods of at least CHECKED_SIZE million
# and differed in none (2026-12-09: 12 of 13 affected Nasdaq companies matched in every period, 103 of 103; PAYO
# matched in none).
CHECKED_MIN = 2
CHECKED_SIZE = 1.0


def stored(versions, k):
    """(value, day seen) of field k in a period's versions; revenue only from versions seen before TOTAL_GONE."""
    use = [v for v in versions if k != 'revenue' or v['seen'] < TOTAL_GONE]
    seen = [v['seen'] for v in use if v['values'].get(k) is not None]
    return (vintages.current(use)[k], seen[-1]) if seen else (None, None)


def hold(rec, entry):
    """Fill HELD figures that are missing in `rec` from the store entry of the same company (vintages.py)."""
    held = {}
    for kind in vintages.KINDS:
        for period, vals in (rec.get(kind) or {}).items():
            versions = ((entry or {}).get(kind) or {}).get(period) or []
            for k in HELD:
                if vals.get(k) is not None:
                    continue
                value, seen = stored(versions, k)
                if value is not None:
                    vals[k] = value
                    held.setdefault(kind, {}).setdefault(period, {})[k] = seen
    if held:
        for kind, periods in held.items():          # a record carried over from the previous file keeps its marks
            for period, fields in periods.items():
                rec.setdefault('held', {}).setdefault(kind, {}).setdefault(period, {}).update(fields)
    checked = operating_revenue(rec, entry)
    if held or checked:
        rec['ttm'] = trailing(rec.get('quarterly') or {})
    return rec


def operating_revenue(rec, entry):
    """Fill revenue from Operating Revenue (kept aside by normalize as `_oprev` for the periods of this fetch that
    lack revenue). The evidence is those same periods: where the store has Total Revenue seen before TOTAL_GONE and of
    at least CHECKED_SIZE million, Operating Revenue must equal it (to 0.1 million) in all of them, at least
    CHECKED_MIN. Filled periods are listed under `basis` (kind -> period -> {'revenue': 'Operating Revenue'}); a value
    filled here is never evidence later, since it is stored after TOTAL_GONE."""
    oprev = rec.pop('_oprev', None) or {}
    pairs = []
    for kind, periods in oprev.items():
        for period, v in periods.items():
            old, _ = stored(((entry or {}).get(kind) or {}).get(period) or [], 'revenue')
            if old is not None and abs(old) >= CHECKED_SIZE:
                pairs.append(round(abs(old - v), 1) <= 0.1)
    if len(pairs) < CHECKED_MIN or not all(pairs):
        return 0
    n = 0
    for kind, periods in oprev.items():
        for period, v in periods.items():
            vals = (rec.get(kind) or {}).get(period)
            if vals is not None and vals.get('revenue') is None:
                vals['revenue'] = v
                rec.setdefault('basis', {}).setdefault(kind, {}).setdefault(period, {})['revenue'] = 'Operating Revenue'
                n += 1
    return n


def normalize(sym, raw):
    financial = (raw.get('info') or {}).get('sector') == FINANCIAL
    raw, derived_quarter = missing_quarter.fill(raw)
    raw, fixed = common_profit.repair(raw)
    raw, equity_fixed = parent_equity.repair(raw)
    raw, sheet_fixed = balance_rows.repair(raw)
    zeros = common_profit.zeros(raw)

    aside = {}

    def periods(block, limit, name):
        out = {}
        for p in sorted(block, reverse=True)[:limit]:
            vals = {k: scale(k, pick(block[p], k)) for k in ROWS}
            for k in ('revenue', 'ebitda'):
                if vals[k] is None:
                    vals[k] = scale(k, derived(block[p], k, financial))
            if vals['revenue'] is None and block[p].get('Operating Revenue') is not None:   # checked in hold()
                aside.setdefault(name, {})[p] = scale('revenue', block[p]['Operating Revenue'])
            if vals['fcf'] is None and vals['ocf'] is not None and vals['capex'] is not None:
                vals['fcf'] = round(vals['ocf'] + vals['capex'], 1)
            if sum(v is not None for v in vals.values()) >= 5:
                out[p] = vals
        return out
    annual, quarterly = periods(raw['annual'], 5, 'annual'), periods(raw['quarterly'], 6, 'quarterly')
    ttm = trailing(quarterly)
    newer = newer_quarter.find(raw, quarterly)
    raw = newer_quarter.without(raw, quarterly)
    info = raw['info']
    rec = {'currency': info.get('financialCurrency') or info.get('currency'), 'annual': annual, 'quarterly': quarterly, 'ttm': ttm,
           'fetched': raw['fetched'], 'discontinued': discontinued.periods(raw), 'oneoff': oneoff.periods(raw),
           'preferred': preferred.periods(raw)}
    fixed = {kind: [p for p in ps if p in rec[kind]] for kind, ps in fixed.items()}
    if any(fixed.values()):
        rec['commonFixed'] = fixed
    equity_fixed = {kind: ps for kind, ps in ((k, [p for p in ps if p in rec[k]]) for k, ps in equity_fixed.items()) if ps}
    if equity_fixed:
        rec['equityFixed'] = equity_fixed
    derived_quarter = {p: c for p, c in derived_quarter.items() if p in quarterly}
    if derived_quarter:
        rec['derivedQuarter'] = derived_quarter
    sheet_fixed = {kind: ps for kind, ps in ((k, {p: c for p, c in ps.items() if p in rec[k]}) for k, ps in sheet_fixed.items()) if ps}
    if sheet_fixed:
        rec['sheetFixed'] = sheet_fixed
    if newer:
        rec['newerQuarter'] = newer
    sold_cash = discontinued.cash_periods(raw)
    if sold_cash:
        rec['discontinuedCash'] = sold_cash
    fleet = resale.recurring(raw)
    if fleet:
        rec['resale'] = fleet
    running = oneoff.recurring(raw)
    if running:
        rec['recurring'] = running
    if zeros:
        rec['_zeros'] = zeros
    if aside:
        rec['_oprev'] = {kind: {p: v for p, v in periods_.items() if p in rec[kind]} for kind, periods_ in aside.items()}
    rec['info'] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in info.items()
                   if k not in ('longBusinessSummary', 'earningsTimestamp', 'exDividendDate', 'mostRecentQuarter') and v is not None}
    summary = info.get('longBusinessSummary') or ''
    rec['summary'] = summary[:700] + ('…' if len(summary) > 700 else '')
    for k in ('earningsTimestamp', 'exDividendDate'):
        if isinstance(info.get(k), (int, float)):
            rec[k.replace('Timestamp', 'Date')] = datetime.fromtimestamp(info[k], timezone.utc).date().isoformat()
    for k in ('nextEarnings', 'epsEstimate', 'revenueEstimate', 'ratings', 'splits'):
        if raw.get(k) is not None:
            rec[k] = raw[k]
    return rec


def keep_splits(rec, old):
    """Union of the new and the stored splits by day: a throttled request can come back empty, and a split does not
    disappear. The new ratio wins on the same day."""
    merged = {**dict((old or {}).get('splits') or []), **dict(rec.get('splits') or [])}
    if merged:
        rec['splits'] = [[d, merged[d]] for d in sorted(merged)]
    return rec


def age_days(iso):
    return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds() / 86400 if iso else float('inf')


def read_cache(sym):
    path = CACHE / 'fund' / f'{sym}.json'
    return json.loads(path.read_text()) if path.exists() else None


def download(sym):
    err = None
    for attempt in range(3):
        try:
            raw = fetch(sym)
            (CACHE / 'fund').mkdir(parents=True, exist_ok=True)
            (CACHE / 'fund' / f'{sym}.json').write_text(json.dumps(raw))
            return sym, raw, None
        except Exception as e:  # rate limit ("Invalid Crumb", 429) or transient failure
            err = str(e)[:160]
            time.sleep(5 * (attempt + 1))
    return sym, None, err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-age', type=float, default=6, help='refetch symbols whose data is older than this many days')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--limit', type=int, help='fetch at most this many stale symbols this run (oldest first)')
    ap.add_argument('--offline', action='store_true', help='reprocess the cache and the previous file only')
    args = ap.parse_args()
    members = load('universe.json')['members']
    by_yahoo = {m['yahoo']: m['symbol'] for m in members}
    prev_doc = load('fundamentals.json') or {}
    prev = prev_doc.get('companies', {})
    # Age comes from the committed file as well as the local cache, so a CI run
    # without the cache does not refetch records that are still fresh.
    ages = {}
    for y, code in by_yahoo.items():
        c = read_cache(y)
        ages[y] = min(age_days((prev.get(code) or {}).get('fetched')), age_days(c['fetched']) if c else float('inf'))
    todo = [] if args.offline else sorted((y for y in by_yahoo if ages[y] > args.max_age), key=lambda y: -ages[y])
    if args.limit is not None:
        todo = todo[:args.limit]
    out, gaps = {}, list(prev_doc.get('gaps') or []) if args.offline else []   # reprocessing fills no gap
    with ThreadPoolExecutor(args.workers) as ex:
        futs = [ex.submit(download, y) for y in todo]
        for i, f in enumerate(as_completed(futs), 1):
            y, raw, err = f.result()
            if raw is None:
                gaps.append({'symbol': by_yahoo[y], 'reason': err})
            else:
                out[by_yahoo[y]] = normalize(by_yahoo[y], raw)
            if i % 50 == 0:
                print(f'{i}/{len(todo)}', flush=True)
    for y, code in by_yahoo.items():  # everything not refetched: cache first, then the previous file
        if code in out:
            continue
        c = read_cache(y)
        prev_age = age_days((prev.get(code) or {}).get('fetched'))
        if c and age_days(c['fetched']) <= prev_age:
            out[code] = normalize(code, c)
        elif code in prev:
            out[code] = prev[code]
    # Every version of every period, never overwritten (vintages.py). A store that the previous run had but this
    # one cannot find is not restarted: fundamentals.json is still written and the step fails loudly.
    lost = None
    try:
        store, started = vintages.load_store(prev_doc.get('vintagesStarted'))
    except vintages.LostStore as e:
        lost, store, started = str(e), None, prev_doc.get('vintagesStarted')
    vintages_started = started or now_iso()[:10]
    for code, rec in out.items():
        keep_splits(rec, prev.get(code))
        if store is not None:
            hold(rec, store.get(code))
        if common_profit.fill_zeros(rec, rec.pop('_zeros', None)):    # after hold(): needs the period's EPS
            rec['ttm'] = trailing(rec.get('quarterly') or {})
        rec.pop('_oprev', None)   # unchecked without the store: revenue stays null
        year_quarter.repair(rec)  # last: every step above adds the trailing year up again
    save('fundamentals.json', {**envelope(as_of=now_iso()[:10], sources=['Yahoo Finance (yfinance) mali tablolar ve şirket bilgisi'],
                                         coverage={'companies': len(out), 'gaps': len(gaps)}, methodology=METHOD, validation='partial' if gaps else 'passed',
                                         limitations=['Tek kaynak (Yahoo); SEC karşılaştırması SEC_USER_AGENT tanımlanınca eklenecek. TTM yalnızca dört ardışık çeyrekle.',
                                                      '2026-12-05 itibarıyla Yahoo toplam hasılat, FAVÖK, HBK ve ortalama hisse satırlarını vermiyor: hasılat brüt kâr + satış maliyetinden '
                                                      '(finans şirketlerinde ve önceki dönemlerde toplam hasılatla birebir tutan şirketlerde faaliyet hasılatı), FAVÖK FVÖK + amortismandan hesaplanır; '
                                                      'hasılat, HBK ve seyreltilmiş hisse sayısı, sürüm deposunda olan dönemlerde '
                                                      'Yahoo\'nun o dönem için daha önce verdiği değerdir (`held`, görüldüğü gün), yeni dönemlerde boştur.']),
                               'source': 'Yahoo Finance (yfinance): income_stmt, balance_sheet, cashflow, info, calendar, upgrades_downgrades',
                               'unit': 'milyon, raporlama para birimi; hisse başı değerler birim', 'retrieved': now_iso(),
                               'companies': dict(sorted(out.items())), 'gaps': gaps,
                               'vintagesStarted': vintages_started})
    print(f'{len(todo)} fetched, {len(out)} companies, {len(gaps)} gaps')
    if lost:
        raise SystemExit(f'statement vintages NOT written: {lost}')
    added = vintages.record(store, out)
    total = vintages.save_store(store, started, added)
    print(f"statement vintages: +{added['new']} new, +{added['revised']} revised, +{added['filled']} filled periods; "
          f"{total['periods']} periods, {total['versions']} versions")


if __name__ == '__main__':
    main()
