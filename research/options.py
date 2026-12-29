"""Option-implied measures for the largest members from Yahoo option chains (yfinance).

For each of the --top largest members:
- iv30: at-the-money implied volatility of the expiry nearest 30 days
  (average of the call and put at the strike nearest spot),
- rv30: realised volatility of the last 21 trading days (annualised),
- skew: implied volatility of the put near 90% of spot minus the call near
  110% of spot, same expiry,
- pcVol / pcOi: put/call volume and open interest ratios, same expiry,
- expected move into the next earnings date (only when it is at most 21 days
  away): at-the-money straddle mid price of the first expiry after the
  announcement, divided by spot. It includes the ordinary drift until that
  expiry, as the common "expected move" does. eventMove estimates the
  announcement day alone: the implied variance of the expiry after the
  announcement minus the ordinary days priced by the last expiry before it
  (E|move| = 0.8 sigma). It is compared with past one-day reactions and left
  empty when no pre-announcement expiry exists or the difference is negative.

Quotes are delayed. A strike is used only with a live two-sided quote whose half spread is worth at most
MAX_IV_ERROR of implied volatility (`usable`); until options@2 a strike without a bid counted, and TJX led
the skew table on a put nobody bid for. A chain without a single bid keeps the previous record.
A failed symbol keeps its previous record, marked with its own date.
"""
import argparse
import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import numpy as np
import pandas as pd
import yfinance as yf

from common import CACHE, clean, load, now_iso, save, envelope


def mid(row):
    b, a = row.get('bid') or 0, row.get('ask') or 0
    if b > 0 and a > 0:
        return (a + b) / 2
    return row.get('lastPrice') or None


METHOD = 'options@2'
MAX_IV_ERROR = 0.05     # half the bid-ask spread, in volatility points (5 points)
MAX_ATM_ERROR = 0.10    # for iv30, the mean of two quotes and never a difference
MAX_PARITY_GAP = 0.10   # put minus call at the money; more means a large dividend inside the term, not fear


def usable(row, spot, days, error=MAX_IV_ERROR):
    """True when the quote pins the implied volatility down: bid and ask present, and half their distance over the
    option's vega (Black-Scholes, no rate) is at most `error`."""
    b, a, iv = row.get('bid') or 0, row.get('ask') or 0, row.get('impliedVolatility') or 0
    if not (b > 0 and a >= b and iv > 0.01 and days > 0):
        return False
    sd = iv * math.sqrt(days / 365)
    d1 = math.log(spot / row['strike']) / sd + sd / 2
    vega = spot * math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi) * math.sqrt(days / 365)
    return vega > 0 and (a - b) / 2 / vega <= error


def near(df, k, spot, days, tol=0.04, error=MAX_IV_ERROR):
    """Strike nearest k with a usable quote, or None if the nearest is more than tol away."""
    df = df[[usable(r, spot, days, error) for r in df.to_dict('records')]]
    if df.empty:
        return None
    row = df.iloc[(df['strike'] - k).abs().argsort().iloc[0]]
    return row if abs(row['strike'] / k - 1) <= tol else None


def straddle(calls, puts, spot, days):
    """Call and put at the same strike nearest the price, both with a usable quote, or (None, None)."""
    both = set(calls['strike']) & set(puts['strike'])
    ok = lambda df: {r['strike'] for r in df.to_dict('records') if r['strike'] in both and usable(r, spot, days)}
    strikes = [k for k in ok(calls) & ok(puts) if abs(k / spot - 1) <= 0.04]
    if not strikes:
        return None, None
    k = min(strikes, key=lambda x: abs(x - spot))
    return calls[calls['strike'] == k].iloc[0], puts[puts['strike'] == k].iloc[0]


def one(sym, yahoo, spot, earn):
    t = yf.Ticker(yahoo)
    exps = list(t.options or [])
    if not exps:
        raise RuntimeError('opsiyon vadesi yok')
    today = date.today()
    days = {e: (date.fromisoformat(e) - today).days for e in exps}
    e30 = min((e for e in exps if days[e] >= 14), key=lambda e: abs(days[e] - 30), default=None)
    ch = t.option_chain(e30)
    calls, puts = ch.calls, ch.puts
    if not ((calls['bid'].fillna(0) > 0).any() or (puts['bid'].fillna(0) > 0).any()):
        raise RuntimeError('canlı kotasyon yok')
    c, p = (near(x, spot, spot, days[e30], error=MAX_ATM_ERROR) for x in (calls, puts))
    rec = {'exp30': e30, 'days30': days[e30]}
    if c is not None and p is not None:
        rec['iv30'] = clean((c['impliedVolatility'] + p['impliedVolatility']) / 2, 4)
    p90, c110 = near(puts, spot * 0.9, spot, days[e30]), near(calls, spot * 1.1, spot, days[e30])
    # Yahoo's implied volatilities ignore dividends: a large one lifts every put and lowers every call (PGR's yearly payment,
    # 0.51 against 0.15 at the money), which would read as fear of a fall.
    level = c is not None and p is not None and abs(p['impliedVolatility'] - c['impliedVolatility']) <= MAX_PARITY_GAP
    if p90 is not None and c110 is not None and level:
        rec['skew'] = clean(p90['impliedVolatility'] - c110['impliedVolatility'], 4)
    cv, pv = calls['volume'].fillna(0).sum(), puts['volume'].fillna(0).sum()
    co, po = calls['openInterest'].fillna(0).sum(), puts['openInterest'].fillna(0).sum()
    rec['pcVol'] = clean(pv / cv, 2) if cv else None
    rec['pcOi'] = clean(po / co, 2) if co else None
    if earn:
        ed = date.fromisoformat(earn[:10])
        if today <= ed < date.fromisoformat(e30):
            rec['earnInside'] = earn[:10]       # iv30 and ivRv then hold the announcement day too
        # Only near announcements: for a distant date the straddle mostly prices ordinary drift, not the event.
        after = [e for e in exps if date.fromisoformat(e) > ed and 0 <= (ed - today).days <= 21]
        if after:
            ee = after[0]
            che = ch if ee == e30 else t.option_chain(ee)
            ce, pe = straddle(che.calls, che.puts, spot, days[ee])
            if ce is not None and pe is not None and mid(ce) and mid(pe):
                move = (mid(ce) + mid(pe)) / spot
                ta = max(int(np.busday_count(today, date.fromisoformat(ee))), 1)
                rec.update({'earnDate': earn[:10], 'earnExp': ee, 'expMove': clean(move, 4), 'tradingDays': ta})
                # Event-day move: the expiry before the announcement prices ordinary days only. Variance
                # beyond that in the post-announcement expiry is attributed to the announcement day.
                before = [e for e in exps if date.fromisoformat(e) < ed and (date.fromisoformat(e) - today).days >= 1]
                if before:
                    chb = t.option_chain(before[-1])
                    cb, pb = near(chb.calls, spot, spot, days[before[-1]]), near(chb.puts, spot, spot, days[before[-1]])
                    if cb is not None and pb is not None:
                        sa = (ce['impliedVolatility'] + pe['impliedVolatility']) / 2
                        sb = (cb['impliedVolatility'] + pb['impliedVolatility']) / 2
                        var = sa ** 2 * ta / 252 - sb ** 2 * (ta - 1) / 252
                        if var > 0:
                            rec['eventMove'] = clean(0.8 * np.sqrt(var), 4)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--top', type=int, default=100)
    ap.add_argument('--workers', type=int, default=2)
    args = ap.parse_args()
    fund = load('fundamentals.json')['companies']
    prices = load('prices.json')['companies']
    uni = {m['symbol']: m['yahoo'] for m in load('universe.json')['members']}
    top = sorted((s for s in fund if s in prices), key=lambda s: -((fund[s].get('info') or {}).get('marketCap') or 0))[:args.top]
    close = pd.read_pickle(CACHE / 'close.pkl')
    old = load('options.json') or {}
    prev = old.get('companies', {})
    if old.get('methodologyVersion') != METHOD:      # a skew of the earlier rule may rest on a quote nobody made
        prev = {s: {k: v for k, v in r.items() if k != 'skew'} for s, r in prev.items()}
    out, gaps = {}, []

    def job(s):
        spot = prices[s]['close']
        earn = (fund[s].get('nextEarnings') or [None])[0]
        for attempt in range(3):
            try:
                rec = one(s, uni[s], spot, earn)
                break
            except Exception as e:
                err = str(e)[:140]
                time.sleep(4 * (attempt + 1))
        else:
            return s, None, err
        r = close[uni[s]].pct_change(fill_method=None).dropna().iloc[-21:]
        rec['rv30'] = clean(r.std() * np.sqrt(252), 4)
        if rec.get('iv30') and rec['rv30']:
            rec['ivRv'] = clean(rec['iv30'] / rec['rv30'], 2)
        rec['date'] = date.today().isoformat()
        return s, rec, None

    with ThreadPoolExecutor(args.workers) as ex:
        for s, rec, err in ex.map(job, top):
            if rec:
                out[s] = rec
            else:
                gaps.append({'symbol': s, 'reason': err})
                if s in prev:
                    out[s] = prev[s]
    save('options.json', {**envelope(as_of=now_iso()[:10], sources=['Yahoo Finance opsiyon zincirleri (yfinance), gecikmeli'],
                                     coverage={'companies': len(out), 'gaps': len(gaps)}, methodology=METHOD,
                                     limitations=['Gecikmeli kotasyon; alış teklifi olmayan ya da alış-satış farkı örtük oynaklıkta 5 puandan fazla belirsizlik bırakan kontratlar kullanılmaz; o ölçü boş kalır.']),
                          'generated': now_iso(), 'source': 'Yahoo Finance opsiyon zincirleri (yfinance), gecikmeli', 'top': args.top,
                          'companies': out, 'gaps': gaps})
    print(f'{len(out)} with options data, {len(gaps)} gaps')


if __name__ == '__main__':
    main()
