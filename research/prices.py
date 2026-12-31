"""Daily prices from Yahoo Finance via yfinance (no key).

Writes:
- data/prices.json: latest close and derived price measures per member
  (returns, 52-week range, volatility, beta against SPY, RSI, 200-day gap).
- data/price-history.json: five years of weekly closes per member and for the
  benchmark ETFs, for the charts. Dates are ISO strings.

Prices are split- and dividend-adjusted (auto_adjust=True), so returns are
total returns. price_checks.py flags bad stretches (one-day spikes, unadjusted splits, frozen
closes) and each flagged series starts after them, before any measure is computed. Members with too little history keep null measures.
"""
import argparse

import numpy as np
import pandas as pd
import yfinance as yf

from common import BARS, NYSE_CLOSED, CLOSE, CACHE, DOLLAR_VOLUME, clean, drop_unfinished, load, now_iso, save, envelope
from common import weekly as weekly_last
import price_checks

BENCH = {'SPY': 'S&P 500 (SPY)', 'QQQ': 'Nasdaq 100 (QQQ)', 'IWM': 'Russell 2000 (IWM)',
         'XLK': 'Teknoloji', 'XLF': 'Finans', 'XLV': 'Sağlık', 'XLY': 'Tüketici (döngüsel)', 'XLP': 'Tüketici (temel)',
         'XLE': 'Enerji', 'XLI': 'Sanayi', 'XLB': 'Hammadde', 'XLU': 'Kamu hizmetleri', 'XLRE': 'Gayrimenkul',
         'XLC': 'İletişim', 'TLT': 'ABD 20+ yıl tahvil', 'GLD': 'Altın', 'UUP': 'Dolar endeksi (UUP)'}
SECTOR_ETF = {'Information Technology': 'XLK', 'Financials': 'XLF', 'Health Care': 'XLV',
              'Consumer Discretionary': 'XLY', 'Consumer Staples': 'XLP', 'Energy': 'XLE', 'Industrials': 'XLI',
              'Materials': 'XLB', 'Utilities': 'XLU', 'Real Estate': 'XLRE', 'Communication Services': 'XLC'}


def download(tickers, period):
    """Closes adjusted for splits and dividends, volume, closes adjusted for splits only, dividends per share, and the open,
    high and low of the same bars (split-adjusted)."""
    frames = []
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        df = yf.download(chunk, period=period, interval='1d', auto_adjust=False, actions=True, progress=False, threads=True, group_by='column')
        frames.append(df)
    df = drop_unfinished(pd.concat(frames, axis=1))   # a run during the session gets no partial bar
    return df['Adj Close'], df['Volume'], df['Close'], df['Dividends'], {k: df[k] for k in ('Open', 'High', 'Low')}


def daily_bars(ohl, raw, checked, days=400):
    """The last year's daily bars as traded (split-adjusted, dividends not taken out) for smc.py, on the days the price
    check kept. A bar without all four prices is left out whole; only the newest may lack its open (quote_bars), which
    smc.py does not use."""
    frame = {**ohl, 'Close': raw}
    recent = checked.index[checked.index > checked.index[-1] - pd.Timedelta(days=days)]
    frame = {k: v.reindex(index=recent, columns=checked.columns) for k, v in frame.items()}
    whole = checked.loc[recent].notna()
    for k, v in frame.items():
        known = v.gt(0)
        if k == 'Open':
            known.iloc[-1] |= v.iloc[-1].isna()
        whole &= known
    return pd.concat({k: v.where(whole).astype('float64') for k, v in frame.items()}, axis=1)


def quote_bars(ohl, raw, quoted):
    """(ohl, raw) with the newest bar's high, low and close from Yahoo's closing quote where price_newest_bar took the close
    there: without them the Smart Money reading stayed a session behind (2026-12-30). The open is not in the quote and stays
    missing. Removes the ranges from `quoted`."""
    ranges = (quoted or {}).pop('ranges', None) or {}
    if not ranges:
        return ohl, raw
    last, high, low, raw = raw.index[-1], ohl['High'].copy(), ohl['Low'].copy(), raw.copy()
    for c, (price, hi, lo) in ranges.items():
        if hi and lo and lo * 0.999 <= price <= hi * 1.001:
            high.at[last, c], low.at[last, c], raw.at[last, c] = hi, lo, price
    return {**ohl, 'High': high, 'Low': low}, raw


def paid_per_share(div, last):
    """Dividends per share of the last twelve months to `last`; 0.0 when none was paid.

    A calendar year holds a payment twice, or misses it, when its day moves by a few days (FERG five quarters, MO three),
    so the year is counted back from the newest ex-dividend day: 350 days, none of them older than 380 days today."""
    d = div.dropna()
    d = d[(d > 0) & (d.index <= last) & (d.index > last - pd.Timedelta(days=380))]
    if d.empty or (last - d.index[-1]).days > 365:
        return 0.0
    d = d[d.index > d.index[-1] - pd.Timedelta(days=350)]
    # A quarterly payer whose calendar moved pays five times within a year (FERG: 2 January to 20 November); the fifth is
    # no part of a year's rate. Payments near the usual amount only: a special one stays.
    usual = d[(d / d.median() - 1).abs() < 0.35]
    if len(usual) > 4 and 60 <= pd.Series(usual.index).diff().dt.days.median() <= 115:
        d = d.drop(usual.index[:-4])
    return clean(d.sum(), 4)


def traded_start(close, volume, members):
    """`close` without the bars before a member's first trade: Yahoo opens a new listing with a quote nobody traded at (MFP
    110.5 on no volume, 35 the next session), which stood as a 68% loss and as its 52-week high."""
    out = close.copy()
    for c in members:
        if c in out and c in volume:
            traded = volume[c].gt(0)
            priced = out[c].first_valid_index()
            if priced is not None and traded.any() and traded.idxmax() > priced:
                out.loc[out.index < traded.idxmax(), c] = np.nan
    return out


def price_range(raw, checked):
    """Highest and lowest close of the last year as traded. The dividend-adjusted series lowers every earlier close, so a
    share with a high yield seemed to stand at its top. Only days the price check kept."""
    s = checked.dropna()
    year = s[s.index > s.index[-1] - pd.Timedelta(days=365)]
    traded = raw.reindex(year.index).fillna(year)      # a kept or quoted close has no traded one beside it
    return clean(traded.max(), 2), clean(traded.min(), 2)


def ret(s, days):
    s = s.dropna()
    if len(s) < 2:
        return None
    end = s.index[-1]
    past = s[s.index <= end - pd.Timedelta(days=days)]
    if past.empty or (end - past.index[-1]).days > days + 7:
        return None
    return clean(s.iloc[-1] / past.iloc[-1] - 1, 4)


def rsi(s, n=14):
    d = s.diff().dropna()
    if len(d) < n * 3:
        return None
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return clean(100 - 100 / (1 + up.iloc[-1] / dn.iloc[-1]), 1) if dn.iloc[-1] else None


def measures(s, vol, spy):
    s = s.dropna()
    if len(s) < 30:
        return None
    last = s.index[-1]
    year = s[s.index > last - pd.Timedelta(days=365)]
    r = year.pct_change().dropna()
    m = {'date': last.date().isoformat(), 'close': clean(s.iloc[-1], 2),
         'd1': clean(s.iloc[-1] / s.iloc[-2] - 1, 4), 'w1': ret(s, 7), 'm1': ret(s, 30), 'm3': ret(s, 91),
         'm6': ret(s, 182), 'y1': ret(s, 365), 'y3': ret(s, 365 * 3), 'y5': ret(s, 365 * 5 - 5)}
    ytd = s[s.index.year < last.year]
    m['ytd'] = clean(s.iloc[-1] / ytd.iloc[-1] - 1, 4) if len(ytd) else None
    m['hi52'], m['lo52'] = clean(year.max(), 2), clean(year.min(), 2)
    m['vol'] = clean(r.std() * np.sqrt(252), 4) if len(r) > 120 else None
    if len(r) > 120:
        joined = pd.concat([r, spy.pct_change()], axis=1, join='inner').dropna()
        joined.columns = ['a', 'b']
        m['beta'] = clean(joined['a'].cov(joined['b']) / joined['b'].var(), 2)
        dd = year / year.cummax() - 1
        m['mdd'] = clean(dd.min(), 4)
    m['rsi'] = rsi(s)
    m['ma200'] = clean(s.iloc[-1] / s.iloc[-200:].mean() - 1, 4) if len(s) >= 200 else None
    v = vol.dropna()
    m['adv'] = clean((v.iloc[-63:] * s.reindex(v.index).iloc[-63:]).mean(), 0) if len(v) > 20 else None
    return m


def weekly(s):
    """Weekly closes for charts and the portfolio ledger; an unfinished week carries its last close's date."""
    w = weekly_last(s)[0].dropna()
    return {'d': [d.date().isoformat() for d in w.index], 'c': [round(float(x), 2) for x in w.values]}


KEEP_RATIO = 0.5    # Yahoo returned less than this share of a series' previous history: keep the previous one
KEEP_MIN = 250      # only series with at least this many previous closes
SPLICE_TOL = 0.01   # new closes are appended when the last common day agrees within 1%
MAX_STALE = 10      # a kept series that cannot be extended is dropped after this many later sessions


def keep_history(new, old, returned=None):
    """`new` (price-checked closes) with the previous run's checked series restored where Yahoo dropped most
    of a history (2026-12-04: AES and TECH, current members, came back with one close).
    - The drop is judged on `returned`, the raw download's closes per ticker (before price_checks), and a
      ticker price_checks cut in this run (new.attrs['trimmed']) is never restored: a cut is not a Yahoo drop.
    - New closes after the previous series' end are appended only when the last day both have agrees within
      SPLICE_TOL (adjusted prices are rescaled after a dividend or split).
    - Otherwise the series stays at its last known close, never filled, for at most MAX_STALE later sessions;
      after that it is left as Yahoo returned it (a gap in prices.json).
    Returns (closes, kept), kept = [{ticker, previous, returned, last, appended}]."""
    if old is None or old.empty:
        return new, []
    cut = new.attrs.get('trimmed') or {}
    out, kept = new.copy(), []
    for c in [c for c in new.columns if c in old.columns and c not in cut]:
        o, n = old[c].dropna(), new[c].dropna()
        got = int(returned[c]) if returned is not None and c in returned else len(n)
        if len(o) < KEEP_MIN or got >= KEEP_RATIO * len(o):
            continue
        o = o[o.index >= new.index[0]]
        common = o.index.intersection(n.index)
        appended = bool(len(common)) and bool(abs(n[common[-1]] / o[common[-1]] - 1) <= SPLICE_TOL)
        if not appended and int((new.index > o.index[-1]).sum()) > MAX_STALE:
            continue
        series = pd.concat([o, n[n.index > o.index[-1]]]) if appended else o
        out = out.reindex(out.index.union(series.index))
        out[c] = series.reindex(out.index)
        kept.append({'ticker': c, 'previous': int(len(o)), 'returned': got,
                     'last': series.index[-1].date().isoformat(), 'appended': appended})
    return out, kept


def unpriced_bars(close, members, sessions=10, share=0.5):
    """Recent sessions Yahoo returned without prices for most members (2026-12-15: the daily bar had volume but no
    open, high, low or close). Among the last `sessions` rows, a day where fewer than `share` of the members priced
    in that window have a close; benchmarks are not counted. Nothing is filled: health.py reports them, the page
    notes a missing latest close, and returns across the hole stay missing."""
    cols = [c for c in members if close is not None and c in close.columns]
    if not cols:
        return []
    recent = close[cols].iloc[-sessions:]
    active = int(recent.notna().any().sum())
    priced = recent.notna().sum(axis=1)
    return [{'date': d.date().isoformat(), 'priced': int(priced[d]), 'members': active}
            for d in recent.index if active and priced[d] < share * active]


RETRY_WITHIN = 13   # hours after a session's 16:00 New York close in which an unpriced newest bar stops the run;
                    # ends before run_plan.RETRY_HOURS (12 h after the 22:17 UTC close slot), so a stop can always be retried


def fresh_unpriced(close, members, now=None, hours=RETRY_WITHIN):
    """The newest bar's date when Yahoo returned it without prices for most members (unpriced_bars) and its close is
    less than `hours` old; else None. 2026-12-17 01:30 UTC: the 12-16 bar came back with 0/503 members priced, the close
    duty was marked done and the day stayed missing until the next weekday's slot. main() then stops before writing
    anything, so the previous files stay and the workflow's unmark step lets the next trigger retry. An older unpriced
    bar is only reported (health.py), never a reason to stop every later run."""
    if close is None or len(close.index) == 0:
        return None
    last = close.index[-1]
    if not any(b['date'] == last.date().isoformat() for b in unpriced_bars(close, members)):
        return None
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    ny = ZoneInfo('America/New_York')
    shut = datetime(last.year, last.month, last.day, 16, 0, tzinfo=ny)
    age = (now or datetime.now(timezone.utc)) - shut
    return last.date().isoformat() if age.total_seconds() < hours * 3600 else None


def missing_session(close, now=None, hours=RETRY_WITHIN):
    """The session that closed less than `hours` ago and has no bar at all in the download; else None. Yahoo posts the
    day's bar late on some evenings: the run then succeeded with the day before, the close duty was marked done and the
    day stayed missing until the next weekday's slot. Past `hours` (or a closure the calendar does not know) the run
    goes on with what there is and health.py and the page report the missing close."""
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    if close is None or len(close.index) == 0:
        return None
    here = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo('America/New_York'))
    for back in (0, 1):
        d = here.date() - timedelta(days=back)
        shut = datetime(d.year, d.month, d.day, 16, 30, tzinfo=here.tzinfo)   # common.drop_unfinished keeps today's bar from 16:30
        if d.weekday() > 4 or d.isoformat() in NYSE_CLOSED or here < shut:
            continue
        late = (here.astimezone(timezone.utc) - shut.astimezone(timezone.utc)).total_seconds() < (hours - 0.5) * 3600
        return d.isoformat() if late and close.index[-1].date() < d else None
    return None


def close_time(day):
    """The minute (hour, minute) New York trading ends on `day` (a date): 13:00 on the regular half days (24 December, the
    Friday after Thanksgiving, 3 July), else 16:00."""
    after_thanksgiving = day.month == 11 and day.weekday() == 4 and 23 <= day.day <= 29
    return (13, 0) if after_thanksgiving or (day.month, day.day) in ((12, 24), (7, 3)) else (16, 0)


SCANNER = 'https://scanner.tradingview.com/america/scan'


def ex_dividends(syms, day, post=None):
    """{symbol: does it trade ex-dividend on `day`} from TradingView's public scanner (one request); a symbol it does not
    know is left out. None when it cannot be read. Yahoo withholds the day's dividend together with the prices of an
    unpriced bar (2026-12-22: APH, VST and five more), so its own answer cannot rule one out."""
    import requests
    ask = {'symbols': {'tickers': [f"{x}:{s.replace('-', '.')}" for s in syms for x in ('NASDAQ', 'NYSE', 'AMEX', 'CBOE')]},
           'columns': ['dividend_ex_date_recent', 'dividend_ex_date_upcoming']}
    try:
        rows = (post or (lambda b: requests.post(SCANNER, json=b, timeout=40, headers={'User-Agent': 'Mozilla/5.0'}).json()))(ask)['data']
        on = lambda t: t is not None and pd.Timestamp(t, unit='s').date() == day
        return {r['s'].split(':')[1].replace('.', '-'): any(on(t) for t in r['d']) for r in rows}
    except Exception as e:
        print(f'ex-dividend dates: {type(e).__name__}')
        return None


def quote_close(q, day, ex=False):
    """The official close of `day` from Yahoo's quote of a ticker, or None. q: price, time (unix seconds of the last
    regular trade), date of Yahoo's newest row, dividend and split of that row, prevClose and prevAdj (the session
    before, raw and adjusted); ex: the share trades ex-dividend that day (ex_dividends).
    Used only when the row is that day's and the time is its close or later. Not on a split day, nor when the move
    could be a split Yahoo has not reported (3:2 or more). On an ex-dividend day only when Yahoo has already adjusted
    the session before, or the change would carry the dividend as a loss."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    if not q or not q.get('price') or not q.get('time') or not q['price'] > 0 or q.get('split') or q.get('date') != day:
        return None
    at = datetime.fromtimestamp(q['time'], ZoneInfo('America/New_York'))
    c, a, div = q.get('prevClose'), q.get('prevAdj'), q.get('dividend')
    if at.date() != day or (at.hour, at.minute) < close_time(day) or not c or not 0.7 < q['price'] / c < 1.45:
        return None
    if (ex or div) and (not div or not a or abs((c - a) - div) > 0.1 * div):
        return None
    return float(q['price'])


def fetch_quote(sym):
    """One ticker's quote for quote_close, from the metadata of Yahoo's chart answer."""
    try:
        t = yf.Ticker(sym)
        h = t.history(period='5d', interval='1d', auto_adjust=False)
        m = t.history_metadata or {}
    except Exception as e:   # one ticker's failed request leaves that close missing
        print(f'{sym}: quote {type(e).__name__}')
        return None
    if len(h) < 2:
        return None
    at = m.get('regularMarketTime')
    value = lambda row, col: float(h[col].iloc[row]) if col in h and pd.notna(h[col].iloc[row]) else None
    return {'price': m.get('regularMarketPrice'), 'high': m.get('regularMarketDayHigh'), 'low': m.get('regularMarketDayLow'), 'time': at.timestamp() if hasattr(at, 'timestamp') else at, 'date': h.index[-1].date(),
            'dividend': value(-1, 'Dividends'), 'split': value(-1, 'Stock Splits'),
            'prevClose': value(-2, 'Close'), 'prevAdj': value(-2, 'Adj Close')}


def price_newest_bar(close, members, fetch=fetch_quote, exdiv=ex_dividends):
    """Yahoo sometimes returns the newest session's bar with volume but without prices for hours (2026-12-16, 2026-12-22)
    while the same answer carries the official closing price (regularMarketPrice; 2026-12-22: equal to TradingView's
    close of that day for every company compared). When most members have no price in the newest bar, their close is
    read from there; nothing is estimated. A close stays missing when it cannot be verified: shares trading
    ex-dividend (`exDividend`), and those whose quote or ex-dividend date could not be read (`missing`). Without the
    ex-dividend dates nothing is read at all. The next run takes Yahoo's daily bar again.
    Returns (closes, {date, priced, exDividend, missing, ranges} or None); ranges: {ticker: (close, day's high, low)}."""
    if close is None or len(close.index) == 0:
        return close, None
    last = close.index[-1]
    if not any(b['date'] == last.date().isoformat() for b in unpriced_bars(close, members)):
        return close, None
    from concurrent.futures import ThreadPoolExecutor
    day = last.date()
    todo = [c for c in close.columns if pd.isna(close.at[last, c]) and close[c].notna().any()]
    ex = exdiv(todo, day)
    if ex is None:
        return close, None
    ask = [c for c in todo if c in ex]
    with ThreadPoolExecutor(8) as pool:
        quotes = dict(zip(ask, pool.map(fetch, ask)))
    got = {c: quote_close(q, day, ex[c]) for c, q in quotes.items()}
    out = close.copy()
    for c, v in got.items():
        if v is not None:
            out.at[last, c] = v
    left = [c for c in todo if got.get(c) is None]
    return out, {'date': day.isoformat(), 'priced': len(todo) - len(left), 'exDividend': [c for c in left if ex.get(c)],
                 'missing': [c for c in left if not ex.get(c)],
                 'ranges': {c: (v, quotes[c].get('high'), quotes[c].get('low')) for c, v in got.items() if v is not None}}


def drop_old_day_change(out):
    """A share whose last close is older than the newest one has no change for that day: `d1` is null, or an earlier
    day's change would stand on the map beside the others' (in place)."""
    newest = max((v['date'] for v in out.values()), default=None)
    for v in out.values():
        if v['date'] < newest:
            v['d1'] = None


def absent_sessions(close, now=None, sessions=10):
    """Of the last `sessions` finished NYSE sessions, those without any bar in the download (health.py reports them;
    nothing is filled). A session counts as finished from 16:30 New York, as in common.drop_unfinished."""
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    if close is None or len(close.index) == 0:
        return []
    here = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo('America/New_York'))
    d = here.date() - timedelta(days=0 if (here.hour, here.minute) >= (16, 30) else 1)
    have, first, out, seen = {x.date() for x in close.index}, close.index[0].date(), [], 0
    while seen < sessions and d >= first:
        if d.weekday() < 5 and d.isoformat() not in NYSE_CLOSED:
            seen += 1
            if d not in have:
                out.append(d.isoformat())
        d -= timedelta(days=1)
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--period', default='6y')
    args = ap.parse_args()
    members = load('universe.json')['members']
    syms = [m['yahoo'] for m in members]
    close, volume, raw, dividends, ohl = download(syms + list(BENCH), args.period)
    close, quoted = price_newest_bar(close, syms)   # the newest bar without prices: Yahoo's own closing quote
    if quoted:
        print(f"{quoted['date']}: {quoted['priced']} closes from Yahoo's closing quote, {len(quoted['exDividend'])} ex-dividend and {len(quoted['missing'])} other left missing")
    day = fresh_unpriced(close, syms)
    if day:
        raise SystemExit(f'Yahoo {day} çubuğunu üyelerin çoğu için fiyatsız döndürdü; hiçbir dosya yazılmadı, '
                         'önceki fiyatlar kaldı. Görev sonraki tetiklemede yeniden denenir.')
    day = missing_session(close)
    if day:
        raise SystemExit(f'Yahoo {day} seansının çubuğunu henüz vermedi (son çubuk {close.index[-1].date()}); hiçbir dosya '
                         'yazılmadı, önceki fiyatlar kaldı. Görev sonraki tetiklemede yeniden denenir.')
    CACHE.mkdir(parents=True, exist_ok=True)
    close = traded_start(close, volume, syms)
    returned = close.notna().sum()   # raw closes per ticker, before the price checks cut anything
    close = price_checks.check(close, volume=volume)   # flags bad stretches, writes price-anomalies.json, starts each flagged series after them
    # a history Yahoo dropped is kept from the previous run (already checked); see keep_history
    close, kept = keep_history(close, pd.read_pickle(CLOSE) if CLOSE.exists() else None, returned)
    volume = volume.reindex(index=close.index)
    close.to_pickle(CLOSE)  # daily closes for every later script
    daily_bars(*quote_bars(ohl, raw, quoted), close).to_pickle(BARS)
    # traded value per day on the kept (trimmed) closes only, for liquidity known at a past decision date
    (close * volume.reindex(index=close.index, columns=close.columns)).astype('float32').to_pickle(DOLLAR_VOLUME)
    spy = close['SPY'].dropna()
    kept_syms = {k['ticker'] for k in kept}
    out, hist, gaps = {}, {}, []
    for m in members:
        y = m['yahoo']
        if y not in close or close[y].dropna().empty:
            gaps.append({'symbol': m['symbol'], 'reason': 'Yahoo fiyat döndürmedi'})
            continue
        meas = measures(close[y], volume[y], spy)
        if not meas:
            gaps.append({'symbol': m['symbol'], 'reason': 'yetersiz geçmiş'})
            continue
        meas['hi52'], meas['lo52'] = price_range(raw[y], close[y])
        if y not in kept_syms:      # Yahoo's dividends come with its prices
            meas['dps'] = paid_per_share(dividends[y], close[y].dropna().index[-1])
        etf = SECTOR_ETF.get(m['sector'])
        if etf and meas.get('y1') is not None:
            e = ret(close[etf], 365)
            meas['relSector'] = clean((1 + meas['y1']) / (1 + e) - 1, 4) if e is not None else None
        s1 = ret(spy, 365)
        if meas.get('y1') is not None and s1 is not None:
            meas['relSpy'] = clean((1 + meas['y1']) / (1 + s1) - 1, 4)
        out[m['symbol']] = meas
        hist[m['symbol']] = weekly(close[y].iloc[-260 * 5:])
    drop_old_day_change(out)
    bench = {}
    for b, label in BENCH.items():
        if b in close and not close[b].dropna().empty:
            bench[b] = {'label': label, **(measures(close[b], volume[b], spy) or {}), 'weekly': weekly(close[b].iloc[-260 * 5:])}
    meta = {'source': 'Yahoo Finance (yfinance), düzeltilmiş kapanış', 'retrieved': now_iso(),
            'asOf': max(v['date'] for v in out.values()) if out else None}
    if out:   # data contract (contract.py); asOf above is the same newest close date
        meta = {**envelope(as_of=meta['asOf'], sources=['Yahoo Finance (yfinance) düzeltilmiş kapanış ve hacim'],
                           coverage={'companies': len(out), 'gaps': len(gaps)}, methodology='prices@1',
                           validation='passed' if len(out) >= 0.9 * (len(out) + len(gaps)) else 'partial',
                           limitations=['Bölünme ve temettüye göre düzeltilmiş kapanış (Yahoo); gecikmeli, gün sonu.']), **meta}
    save('prices.json', {**meta, 'companies': out, 'benchmarks': {k: {x: y for x, y in v.items() if x != 'weekly'} for k, v in bench.items()},
                         'sectorEtf': SECTOR_ETF, 'gaps': gaps, 'historyKept': kept,
                         'unpricedBars': unpriced_bars(close, syms), 'absentSessions': absent_sessions(close),
                         'quoteCloses': quoted})
    save('price-history.json', {**meta, 'companies': hist, 'benchmarks': {k: {'label': v['label'], **v['weekly']} for k, v in bench.items()}})
    print(f"{len(out)} priced, {len(gaps)} gaps, as of {meta['asOf']}")


if __name__ == '__main__':
    main()
