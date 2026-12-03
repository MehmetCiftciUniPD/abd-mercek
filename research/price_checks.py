"""Checks of the daily adjusted closes (.cache/close.pkl, written by prices.py) for data errors.

US exchanges have no daily price limit, so BIST's rule (a move beyond the limit) does not apply.
Large moves on news are real. These patterns are not, or need a look:
  spike       a one-day move of at least 20% that the next close undoes to within 5% of the close
              before it, while SPY moved less than 5% on both days, that is also extreme for the share
              itself (at least 6 robust standard deviations, from the median absolute deviation of its
              daily returns over the 60 sessions before, so an earlier bad print does not hide a later
              one; with fewer than 20 such returns, e.g. a new listing, the move counts as extreme) and
              did not trade heavily (share volume under 5 times its median of the 60 sessions before,
              so quarterly expiry days at about 3 times do not excuse it): a bad print. Volatile small caps make ±20% round trips on news, with heavy volume; those
              are real (Nasdaq, 2026-12-03: 69 such moves, nearly all on 2-900 times normal volume)
  split_like  a move of at least 30% within 3% of a common split ratio (2:1, 3:1, 4:1, 5:1, 10:1 or
              the reverse) that the next close does not undo. When Yahoo records a split that day the
              series missed it and is cut there; without a record it may be a real ±50% move and is
              only reported
  stale       five or more consecutive identical closes while SPY moved: carried-forward prices
              (often the history of an earlier, foreign listing, or days without a trade); the shorter
              repeats that follow within 15 trading days belong to the same stretch. A run that traded
              actively (median volume at least half of the 60 sessions before it, with a different volume
              every day, so a duplicated row does not pass) is a price held by a pending cash takeover,
              not carried forward, and is not flagged
prices.py runs the checks on every download, writes data/price-anomalies.json
(nasdaq-price-anomalies.json for MERCEK_UNIVERSE=nasdaq) and then trims: a flagged share's series
starts after its last flagged day (on the day itself for a split-like jump, whose close is already
on the new scale), so no return, volatility, beta or chart spans a bad stretch. Nothing is filled.
The trimmed cache (.cache/close.pkl) is what every later script reads; it records the trim in
`attrs['trimmed']`, and running this file by hand on such a cache only prints the flags.
"""
import numpy as np
import pandas as pd

from common import CLOSE, envelope, now_iso, save

SPIKE, UNDO = 0.20, 0.05
MARKET_CALM = 0.05
Z_MIN, HEAVY = 6.0, 5.0          # own-volatility (robust) and volume tests of a spike
LOOKBACK, LOOKBACK_MIN = 60, 20
SPLIT_MOVE, SPLIT_TOL = 0.30, 0.03
RATIOS = (2, 3, 4, 5, 10, 1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 10)
STALE_DAYS = 5
TAIL = 15
PINNED = 0.5                     # volume share above which an unchanged price is a pinned (traded) price


def spikes(r, market, volume=None):
    """{ticker: [(day, move, next move)]} for one-day moves the next close undoes, on days the market itself
    moved less than MARKET_CALM both days (a whole-market swing such as 9 April 2025 is real), that are at
    least Z_MIN robust standard deviations (1.4826 x the median absolute deviation) of the share's own returns
    over the LOOKBACK sessions before (with fewer than LOOKBACK_MIN of them the scale is unknown and the move
    counts as extreme) and, when `volume` (share volume, same shape) is given, on a day whose volume is under
    HEAVY times its median of the LOOKBACK sessions before (heavy trading means a real move; unknown volume
    does not block the flag)."""
    nxt = r.shift(-1)
    m = market.pct_change(fill_method=None).reindex(r.index)
    calm = (m.abs() < MARKET_CALM) & (m.shift(-1).abs() < MARKET_CALM)
    hit = (r.abs() >= SPIKE) & (np.sign(nxt) == -np.sign(r)) & (((1 + r) * (1 + nxt) - 1).abs() < UNDO)
    hit = hit.mul(calm, axis=0).astype(bool)
    med = r.rolling(LOOKBACK, min_periods=LOOKBACK_MIN).median()
    scale = 1.4826 * (r - med.shift(1)).abs().rolling(LOOKBACK, min_periods=LOOKBACK_MIN).median().shift(1)
    hit &= ~(r.abs() < Z_MIN * scale)          # unknown scale: not excused
    if volume is not None:
        v = volume.reindex(index=r.index, columns=r.columns).astype(float)
        base = v.where(v > 0).rolling(LOOKBACK, min_periods=LOOKBACK_MIN).median().shift(1)
        hit &= ~(v >= HEAVY * base).fillna(False)
    return {t: [(d, float(r.at[d, t]), float(nxt.at[d, t])) for d in r.index[hit[t]]] for t in r.columns if hit[t].any()}


def split_like(r):
    """{ticker: [(day, price ratio)]} for moves near a split ratio that are not undone the next day."""
    ratio, nxt = 1 + r, r.shift(-1)
    near = pd.DataFrame(False, index=r.index, columns=r.columns)
    for q in RATIOS:
        near |= (ratio / q - 1).abs() < SPLIT_TOL
    undone = ((1 + r) * (1 + nxt) - 1).abs() < UNDO
    hit = near & (r.abs() >= SPLIT_MOVE) & ~undone
    return {t: [(d, float(ratio.at[d, t])) for d in r.index[hit[t]]] for t in r.columns if hit[t].any()}


def stale_runs(close, market, volume=None):
    """{ticker: [(first day, last day, length, repeats after)]} for runs of at least STALE_DAYS identical closes
    while the market moved. Carried-forward history often goes on in shorter runs (two or three equal closes)
    after the last long one; the last run's end is extended through every further repeat that comes within
    TAIL trading days of the previous one (actively traded shares almost never close unchanged to the cent
    on adjusted data), and the count of those repeats is reported. With `volume`, a run whose median volume is
    at least PINNED times the median of the LOOKBACK sessions before it traded at that price (a cash takeover
    pending) and is skipped; unknown volume does not skip it."""
    out = {}
    mret = market.pct_change(fill_method=None).abs()
    for t in close.columns:
        s = close[t].dropna()
        if len(s) < STALE_DAYS:
            continue
        same = s.diff() == 0
        group = (~same).cumsum()
        v = volume[t].reindex(s.index).astype(float) if volume is not None and t in volume.columns else None
        for _, idx in s.groupby(group).groups.items():
            if len(idx) < STALE_DAYS:
                continue
            if v is not None:
                before = v.loc[:idx[0]].iloc[:-1].tail(LOOKBACK)
                base = before[before > 0].median() if (before > 0).sum() >= LOOKBACK_MIN else np.nan
                run = v.loc[idx]
                if np.isfinite(base) and run.median() >= PINNED * base and run.nunique() == len(run):
                    continue
            moved = mret.reindex(idx[1:]).sum()
            if moved > 0:
                out.setdefault(t, []).append([idx[0], idx[-1], len(idx), 0])
        if t in out:
            last = out[t][-1]
            pos = {d: i for i, d in enumerate(s.index)}
            for d in s.index[same.values]:
                if d > last[1] and pos[d] - pos[last[1]] <= TAIL:
                    last[1], last[3] = d, last[3] + 1
            out[t] = [tuple(x) for x in out[t]]
    return out


def day(d):
    return pd.Timestamp(d).date().isoformat()


def find(close, splits=None, volume=None):
    """{ticker: [flag, ...]} sorted by date, and the counts per kind. `splits` ({ticker: set of ISO days on which
    Yahoo records a split}) marks a split-like jump as recorded (True), not recorded (False) or unknown (None).
    `volume` (same shape as close) lets the spike test skip heavily traded days."""
    market = close['SPY'] if 'SPY' in close.columns else close.mean(axis=1)
    r = close.pct_change(fill_method=None)
    sp, sl, st = spikes(r, market, volume), split_like(r), stale_runs(close, market, volume)
    companies = {}
    for t, items in sp.items():
        companies.setdefault(t, []).extend({'kind': 'spike', 'd': day(d), 'r': round(a, 4), 'next': round(b, 4)} for d, a, b in items)
    for t, items in sl.items():
        known = (splits or {}).get(t)
        companies.setdefault(t, []).extend({'kind': 'split_like', 'd': day(d), 'ratio': round(q, 4),
                                            'recorded': None if known is None else day(d) in known} for d, q in items)
    for t, items in st.items():
        companies.setdefault(t, []).extend({'kind': 'stale', 'd': day(a), 'to': day(b), 'days': n, 'repeatsAfter': k} for a, b, n, k in items)
    for items in companies.values():
        items.sort(key=lambda x: x['d'])
    counts = {'spike': sum(map(len, sp.values())), 'split_like': sum(map(len, sl.values())), 'stale': sum(map(len, st.values()))}
    return dict(sorted(companies.items())), counts


def since(companies, index):
    """{ticker: first kept day} from the flags: the trading day after the last spike or stale run (with its
    tail), or the day of the last split-like jump that Yahoo records as a split (the series did not take it).
    A split-like jump without such a record may be a real ±50% move: it is reported, not cut. A share whose
    last flag is its last day keeps nothing (None)."""
    out = {}
    for t, items in companies.items():
        items = [x for x in items if x['kind'] != 'split_like' or x.get('recorded')]
        if not items:
            continue
        last = None
        for x in items:
            if x['kind'] == 'split_like':
                cand = pd.Timestamp(x['d'])
            else:
                after = index[index > pd.Timestamp(x.get('to', x['d']))]
                cand = after[0] if len(after) else None
            if cand is None:
                last = None
                break
            last = cand if last is None or cand > last else last
        out[t] = last
    return out


def trim(close, starts):
    """Copy of close with each flagged share's values before its first kept day set to NaN (all of them when
    there is none). The cut is recorded in attrs['trimmed']."""
    out = close.copy()
    for t, first in starts.items():
        if t not in out.columns:
            continue
        if first is None:
            out[t] = np.nan
        else:
            out.loc[out.index < first, t] = np.nan
    out.attrs['trimmed'] = {t: (day(f) if f is not None else None) for t, f in starts.items()}
    return out


def write(close, companies, counts, starts):
    as_of = day(close.index[-1])
    meta = envelope(as_of=as_of, sources=['Yahoo Finance düzeltilmiş günlük kapanışlar (prices.py)'],
                    coverage={'tickers': int(close.shape[1]), 'days': int(close.shape[0]), 'flaggedTickers': len(companies), **counts},
                    methodology='price-checks@2',
                    limitations=['ABD borsalarında günlük fiyat sınırı yok; büyük haber hareketleri gerçektir ve işaretlenmez.',
                                 'İşaretli hissenin serisi son işaretli günden sonra başlar; öncesi silinmez ama hiçbir hesapta kullanılmaz, doldurulmaz.'])
    save('price-anomalies.json', {
        **meta, 'generated': now_iso(), 'from': day(close.index[0]), 'to': as_of,
        'rules': {'spike': f'|r| ≥ {SPIKE:.0%}, ertesi gün %{UNDO * 100:.0f} içinde geri döner, hissenin önceki {LOOKBACK} gününün en az {Z_MIN:.0f} standart sapması, hacim önceki {LOOKBACK} günün ortancasının {HEAVY:.0f} katının altında',
                  'split_like': f'|r| ≥ {SPLIT_MOVE:.0%}, bölünme oranına %{SPLIT_TOL * 100:.0f} yakın, geri dönmez',
                  'stale': f'en az {STALE_DAYS} aynı kapanış, SPY hareket ederken; ardından {TAIL} işlem günü içinde gelen kısa tekrarlar dahil; hacmi önceki {LOOKBACK} günün ortancasının %{PINNED * 100:.0f} kadarını aşan seri (bekleyen nakit satın alma fiyatında işlem) sayılmaz'},
        'rule': 'işaretli hissenin serisi son işaretli günden sonra başlar (prices.py); Yahoo kaydı olmayan bölünme benzeri sıçrama yalnızca raporlanır',
        'companies': {t: ({'cut': True, 'since': day(starts[t]) if starts[t] is not None else None} if t in starts else {'cut': False})
                      | {'flags': items} for t, items in companies.items()}})


def recorded_splits(tickers):
    """{ticker: set of ISO days} of Yahoo's split records, only for the few tickers with a split-like jump;
    a ticker whose lookup fails is left out (unknown, so not cut)."""
    import yfinance as yf
    out = {}
    for t in tickers:
        try:
            sp = yf.Ticker(t).splits
            out[t] = {day(d.tz_localize(None) if getattr(d, 'tzinfo', None) else d) for d in sp.index}
        except Exception:
            continue
    return out


def check(close, lookup=recorded_splits, volume=None):
    """Flags, writes the file and returns the trimmed frame (prices.py)."""
    companies, counts = find(close, volume=volume)
    jumps = [t for t, items in companies.items() if any(x['kind'] == 'split_like' for x in items)]
    if jumps:
        companies, counts = find(close, lookup(jumps), volume)
    starts = since(companies, close.index)
    write(close, companies, counts, starts)
    print(f"fiyat denetimi: {counts}, işaretli {len(companies)} hisse: " +
          ', '.join(f"{t} {day(f) if f is not None else 'tümü'}'den" for t, f in starts.items())
          + ''.join(f', {t} kesilmedi' for t in companies if t not in starts))
    return trim(close, starts)


def main():
    close = pd.read_pickle(CLOSE).sort_index()
    if close.attrs.get('trimmed') is not None:
        companies, counts = find(close)
        print('Önbellek zaten kırpılmış (prices.py); dosya yazılmadı. Kırpılmış seride kalan işaretler:', counts)
        return
    check(close)


if __name__ == '__main__':
    main()
