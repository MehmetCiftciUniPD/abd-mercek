"""Smart Money Concepts reading of one year of daily bars: the same rules as the BIST site's research/smc.py.

Reads .cache/bars.pkl (written by prices.py; no download here) and writes smc.json (nasdaq-smc.json): for each company
one `row` for the list's filters and the levels its page names. Definitions follow the open implementation by LuxAlgo
("Smart Money Concepts"):

- Swing points: a bar whose high (low) is the highest (lowest) of the SWING bars on each side; known SWING bars later.
- Structure: a close above the last unbroken swing high is a break up. It is a CHoCH (change of character) when the
  structure was down, otherwise a BOS (break of structure). Mirror for a break down.
- Order block: on a break up, the bar with the lowest low between the broken high and the break; its range is the zone,
  until a later close falls below it. Mirror for a break down.
- Fair value gap: bar 3's low above bar 1's high (up) or its high below bar 1's low (down), at least 0.3 x ATR(14);
  open until price trades through the far edge.
- Liquidity sweep: a bar trades beyond the last unbroken swing low (high) and closes back inside; it counts until a
  later close breaks that level.
- Premium / discount: the last close in the range between the latest swing high and low; above 52.5% / below 47.5%.

Prices are as traded, adjusted for splits only (a dividend does not move a level). A company is read only when its last
bar is the session prices.json stands on and hardly a session of the year lacks its bar; otherwise it is a gap.
"""
import pandas as pd

from common import BARS, CLOSE, envelope, load, save

YEAR = 366    # days of bars read
SWING, ATR_N = 10, 14
NEW = 5       # sessions, the last one included, a break or a sweep counts as new in the filters
MIN_BARS = 60
WHOLE = 0.98  # share of the year's closes that must have a full bar
ROUNDING = 1e-3   # a high below the close (low above it) by no more than this is Yahoo's rounding


def rows_of(o, h, l, c, days=YEAR):
    """[(day, open, high, low, close)] of the last `days` days, without bars that contradict themselves."""
    f = pd.DataFrame({'o': o, 'h': h, 'l': l, 'c': c}).dropna(subset=['h', 'l', 'c'])   # the newest open can be missing (prices.quote_bars); nothing reads it
    f = f[(f['h'] >= f[['o', 'c']].max(axis=1) * (1 - ROUNDING)) & (f['l'] <= f[['o', 'c']].min(axis=1) * (1 + ROUNDING))]
    if f.empty:
        return []
    f = f[f.index > f.index[-1] - pd.Timedelta(days=days)]
    return [(d.date().isoformat(), *map(float, r)) for d, r in zip(f.index, f.to_numpy())]


def structure(day, h, l, c):
    """Breaks, order blocks, swing points and sweeps, session by session: nothing at t reads a later bar (smc-study.py measures these)."""
    n = len(c)
    events, obs, highs, lows = [], [], [], []
    top = bottom = None          # last unbroken swing high / low: [price, index, broken]
    trend, sweeps = 0, []
    for t in range(n):
        i = t - SWING
        if i >= SWING:
            window = range(i - SWING, i + SWING + 1)
            if all(h[i] >= h[k] for k in window) and h[i] > max(h[k] for k in window if k != i) - 1e-12:
                top = [h[i], i, False]
                highs.append(i)
            if all(l[i] <= l[k] for k in window) and l[i] < min(l[k] for k in window if k != i) + 1e-12:
                bottom = [l[i], i, False]
                lows.append(i)
        if top and not top[2] and c[t] > top[0]:
            kind = 'CHoCH' if trend == -1 else 'BOS'
            trend, top[2] = 1, True
            events.append({'k': kind, 'dir': 1, 'level': top[0], 'from': day[top[1]], 'd': day[t]})
            j = min(range(top[1], t), key=lambda k: l[k])
            obs.append({'dir': 1, 'top': h[j], 'bot': l[j], 'd': day[j], 'i': j})
        elif top and not top[2] and h[t] > top[0]:
            sweeps.append((-1, t, top))
        if bottom and not bottom[2] and c[t] < bottom[0]:
            kind = 'CHoCH' if trend == 1 else 'BOS'
            trend, bottom[2] = -1, True
            events.append({'k': kind, 'dir': -1, 'level': bottom[0], 'from': day[bottom[1]], 'd': day[t]})
            j = max(range(bottom[1], t), key=lambda k: h[k])
            obs.append({'dir': -1, 'top': h[j], 'bot': l[j], 'd': day[j], 'i': j})
        elif bottom and not bottom[2] and l[t] < bottom[0]:
            sweeps.append((1, t, bottom))
    return events, obs, highs, lows, sweeps, trend


def analyse(rows):
    n = len(rows)
    day = [r[0] for r in rows]
    o, h, l, c = ([r[k] for r in rows] for k in (1, 2, 3, 4))
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, n)]
    atr = [sum(tr[max(0, i - ATR_N + 1):i + 1]) / min(i + 1, ATR_N) for i in range(n)]

    events, obs, highs, lows, sweeps, trend = structure(day, h, l, c)

    # An order block lives until a close goes through its far side.
    live_obs = [ob for ob in obs if not any((c[k] - ob['bot']) < 0 if ob['dir'] == 1 else (c[k] - ob['top']) > 0 for k in range(ob['i'] + 1, n))]

    fvgs = []
    for i in range(2, n):
        if l[i] > h[i - 2] and l[i] - h[i - 2] >= 0.3 * atr[i]:
            gap = {'dir': 1, 'top': l[i], 'bot': h[i - 2], 'd': day[i - 1]}
            if not any(l[k] < gap['bot'] for k in range(i + 1, n)):
                fvgs.append(gap)
        if h[i] < l[i - 2] and l[i - 2] - h[i] >= 0.3 * atr[i]:
            gap = {'dir': -1, 'top': l[i - 2], 'bot': h[i], 'd': day[i - 1]}
            if not any(h[k] > gap['top'] for k in range(i + 1, n)):
                fvgs.append(gap)

    last = c[-1]
    rng = None
    if highs and lows:
        hi, lo = max(h[highs[-1]:]), min(l[lows[-1]:])
        hi, lo = max(hi, h[highs[-1]]), min(lo, l[lows[-1]])
        if hi > lo:
            pos = (last - lo) / (hi - lo)
            rng = {'hi': hi, 'lo': lo, 'eq': (hi + lo) / 2, 'pos': round(pos, 3),
                   'zone': 'premium' if pos > 0.525 else 'discount' if pos < 0.475 else 'eq'}

    # The level holds while no later close is beyond it, also after a newer swing point has taken its place.
    held = [(way, t, pivot) for way, t, pivot in sweeps if all((x - pivot[0]) * way >= 0 for x in c[t:])]
    swept = [{'dir': way, 'level': pivot[0], 'd': day[t], 'n': n - 1 - t} for way, t, pivot in held[-1:]]
    # For the list's filters: how many sessions ago the last break was, whether the close still stands beyond its level, and
    # the kinds of zone the close is in (1 demand / bullish gap, -1 supply / bearish gap).
    ev = events[-1] if events else None
    marks = {'n': n - 1 - day.index(ev['d']), 'held': (last - ev['level']) * ev['dir'] >= 0} if ev else {}
    inside = lambda items: sorted({z['dir'] for z in items if z['bot'] <= last <= z['top']}, reverse=True)
    here = [{'kind': kind, 'dir': z['dir'], 'top': z['top'], 'bot': z['bot'], 'd': z['d']}
            for kind, items in (('ob', live_obs), ('fvg', fvgs)) for z in items if z['bot'] <= last <= z['top']]
    return {'trend': trend, 'events': events[-5:], 'range': rng, 'here': here, 'last': last,
            'sweep': swept[0] if swept else None, 'marks': {**marks, 'ob': inside(live_obs), 'fvg': inside(fvgs)}}


def brief(result):
    """One line for the list: structure, zone, last break with its age, and what the filters ask for."""
    ev, marks, sweep = (result['events'] or [None])[-1], result['marks'], result['sweep']
    line = {'trend': result['trend'], 'zone': (result['range'] or {}).get('zone'),
            'last': {'k': ev['k'], 'dir': ev['dir'], 'd': ev['d'], 'n': marks['n'], 'held': marks['held']} if ev else None}
    line.update({k: marks[k] for k in ('ob', 'fvg') if marks[k]})
    if sweep and sweep['n'] < NEW:
        line['sweep'] = {'dir': sweep['dir'], 'n': sweep['n']}
    return line


def rnd(v):
    return round(v, 2 if v >= 10 else 4)


def detail(result):
    """What the company's page names: the last breaks, a sweep, the zones the close is in and the range."""
    out = {'events': [{**{k: e[k] for k in ('k', 'dir', 'd')}, 'level': rnd(e['level'])} for e in reversed(result['events'])],
           'here': [{**z, 'top': rnd(z['top']), 'bot': rnd(z['bot'])} for z in result['here']]}
    if result['range']:
        out['range'] = {k: rnd(result['range'][k]) for k in ('lo', 'hi')} | {'pos': result['range']['pos']}
    if result['sweep']:
        out['sweep'] = {**result['sweep'], 'level': rnd(result['sweep']['level'])}
    return out


def read(bars, closes, member, day):
    """(entry, None) or (None, why not) for one company."""
    y = member['yahoo']
    if y not in closes or y not in bars['Close']:
        return None, 'fiyat yok'
    rows = rows_of(*(bars[k][y] for k in ('Open', 'High', 'Low', 'Close')))
    if len(rows) < MIN_BARS:
        return None, 'yeterli günlük mum yok'
    if rows[-1][0] != day:
        return None, 'son seansın mumu yok'
    year = closes[y].dropna()
    year = year[year.index >= pd.Timestamp(rows[0][0])]
    if len(rows) < WHOLE * len(year):
        return None, 'eksik mumlar var'
    result = analyse(rows)
    return {'row': brief(result), **detail(result)}, None


def main():
    members, prices = load('universe.json')['members'], load('prices.json')
    bars, closes, day = pd.read_pickle(BARS), pd.read_pickle(CLOSE), prices['asOf']
    companies, gaps = {}, {}
    for m in members:
        price = prices['companies'].get(m['symbol'])
        if not price:
            continue
        # a price kept from an earlier session (historyKept) gets no reading of a later one beside it
        entry, why = read(bars, closes, m, day) if price['date'] == day else (None, 'son seansın kapanışı yok')
        if entry:
            companies[m['symbol']] = entry
        else:
            gaps[m['symbol']] = why
    if len(companies) < 0.5 * len(prices['companies']):   # the newest bar without its high and low: the earlier reading stays
        raise SystemExit(f'smc: {day} için yalnızca {len(companies)} şirketin tam mumu var; önceki dosya kaldı.')
    meta = envelope(as_of=day, sources=['Yahoo Finance (yfinance) günlük mumlar'], coverage={'companies': len(companies), 'gaps': len(gaps)},
                    methodology='smc@1', validation='passed' if len(gaps) <= 0.1 * len(prices['companies']) else 'partial',
                    limitations=['Kurallar mekaniktir; başka ayarla başka sonuç verir. Hacim ve emir defteri kullanılmaz.',
                                 'Son seansın ya da yılın mumları eksik olan şirket okunmaz.'])
    save('smc.json', {**meta, 'swing': SWING, 'new': NEW, 'companies': companies, 'gaps': gaps})
    up, down = (sum(bool(c['row']['last']) and c['row']['last']['dir'] == w and c['row']['last']['n'] < NEW and c['row']['last']['held'] for c in companies.values()) for w in (1, -1))
    print(f'{len(companies)} companies read, {len(gaps)} gaps, as of {day}; new breaks: {up} up, {down} down')


if __name__ == '__main__':
    main()
