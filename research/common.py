"""Shared helpers: paths, JSON I/O and number cleaning. No network here."""
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
# The cache holds raw downloads and stays outside version control.
CACHE = Path(os.environ.get('MERCEK_CACHE', ROOT / '.cache'))
# Universe: 'sp500' (default) or 'nasdaq' (Nasdaq-listed companies outside the S&P 500).
# Universe-specific files get a 'nasdaq-' prefix; shared files (macro, regime, extras) do not.
UNIVERSE = os.environ.get('MERCEK_UNIVERSE', 'sp500')
UNI_FILES = {'universe.json', 'price-anomalies.json', 'statement-vintages.json', 'prices.json', 'price-history.json', 'fundamentals.json', 'scorecard.json',
             'factors.json', 'risk.json', 'smc.json', 'returns.json', 'earnings.json', 'confidence.json'}
CLOSE = CACHE / ('close.pkl' if UNIVERSE == 'sp500' else f'close-{UNIVERSE}.pkl')
# The last year's daily open, high, low and close of the same shares (smc.py).
BARS = CACHE / ('bars.pkl' if UNIVERSE == 'sp500' else f'bars-{UNIVERSE}.pkl')
# Daily traded value (adjusted close x volume, USD) of the same shares and days, for liquidity at a past date.
DOLLAR_VOLUME = CACHE / ('dollar-volume.pkl' if UNIVERSE == 'sp500' else f'dollar-volume-{UNIVERSE}.pkl')


SESSION_DONE = (16, 30)   # New York time after which Yahoo's daily bar of that day is the close


def drop_unfinished(frame, now=None):
    """Daily download without the bar of a US session still in progress. GitHub starts scheduled runs hours
    late (2026-12-02: a run at 12:34 New York time), and Yahoo then returns that day's bar with the latest
    trade as its close; every later script would read it as a closing price. Before SESSION_DONE on a
    weekday, a last row dated today (New York) is dropped; on a holiday there is no such row."""
    if frame is None or len(frame.index) == 0:
        return frame
    from zoneinfo import ZoneInfo
    ny = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo('America/New_York'))
    if ny.weekday() < 5 and (ny.hour, ny.minute) < SESSION_DONE and frame.index[-1].date() == ny.date():
        return frame.iloc[:-1]
    return frame


def fname(name, universe=None):
    u = universe or UNIVERSE
    return name if u == 'sp500' or name not in UNI_FILES else f'{u}-{name}'


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load(name, default=None, universe=None):
    path = DATA / fname(name, universe)
    if not path.exists():
        return default
    return json.loads(path.read_text())


def save(name, obj, indent=None):
    name = fname(name)
    DATA.mkdir(exist_ok=True)
    tmp = DATA / (name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=indent, separators=None if indent else (',', ':')))
    tmp.replace(DATA / name)


def envelope(*, as_of, sources, coverage, methodology, limitations=(), validation='passed', shared=False):
    """Data-contract keys (contract.py) for a file of the current universe; shared files are 'US'."""
    import contract
    market = 'US' if shared or UNIVERSE == 'sp500' else 'US-NASDAQ'
    return contract.envelope(market, as_of=as_of, sources=sources, coverage=coverage, validation=validation,
                             methodology=methodology, limitations=limitations)


# Full NYSE closures (nyse.com; the same list as NYSE_CLOSED in site/page.html, compared in tests/test_prices_keep.py).
NYSE_CLOSED = frozenset('''
    2026-01-01 2026-01-19 2026-02-16 2026-04-03 2026-05-25 2026-06-19 2026-07-03 2026-09-07 2026-11-26 2026-12-25
    2027-01-01 2027-01-18 2027-02-15 2027-03-26 2027-05-31 2027-06-18 2027-07-05 2027-09-06 2027-11-25 2027-12-24
    2028-01-17 2028-02-21 2028-04-14 2028-05-29 2028-06-19 2028-07-04 2028-09-04 2028-11-23 2028-12-25
    2029-01-01 2029-01-15 2029-02-19 2029-03-30 2029-05-28 2029-06-19 2029-07-04 2029-09-03 2029-11-22 2029-12-25'''.split())


def weekly(obj, today=None):
    """Last close of each week ('W-FRI'), without inventing a date. When the newest observation is before the
    last week's Friday (a week in progress or a lagging series such as FRED), that week
    is labelled with the day of its last observation, not the Friday, and reported as unfinished: callers that
    need full-week changes drop it (until the next observation completes the week). A week whose remaining days are
    all NYSE closures (Thursday 24 Dec 2026, Friday closed) is a full one from that Friday on.
    Returns (weekly frame/series, whether the last week is unfinished)."""
    import pandas as pd
    obj = obj.dropna(how='all') if hasattr(obj, 'columns') else obj.dropna()
    if obj.empty:
        return obj, False
    w = obj.resample('W-FRI').last()
    last_close = obj.index[-1]
    today = pd.Timestamp(today or datetime.now(timezone.utc).date())
    left = pd.bdate_range(last_close.normalize() + pd.Timedelta(days=1), w.index[-1])
    closed = len(left) > 0 and w.index[-1] <= today and all(d.date().isoformat() in NYSE_CLOSED for d in left)
    unfinished = w.index[-1] > last_close and not closed
    if unfinished:
        w.index = w.index[:-1].append(pd.DatetimeIndex([last_close]))
    return w, unfinished


def clean(v, digits=None):
    """A finite float (optionally rounded) or None. NaN and inf become None."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits) if digits is not None else f


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def ratio(a, b, positive=True):
    if not num(a) or not num(b) or b == 0 or (positive and b < 0):
        return None
    return a / b
