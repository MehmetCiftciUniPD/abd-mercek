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
             'factors.json', 'risk.json', 'returns.json', 'earnings.json', 'confidence.json'}
CLOSE = CACHE / ('close.pkl' if UNIVERSE == 'sp500' else f'close-{UNIVERSE}.pkl')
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


def weekly(obj, today=None):
    """Last close of each week ('W-FRI'), without inventing a date. When the newest observation is before the
    last week's Friday (a week in progress, a lagging series such as FRED, or a Friday holiday), that week
    is labelled with the day of its last observation, not the Friday, and reported as unfinished: callers that
    need full-week changes drop it (until the next observation completes the week).
    Returns (weekly frame/series, whether the last week is unfinished)."""
    import pandas as pd
    obj = obj.dropna(how='all') if hasattr(obj, 'columns') else obj.dropna()
    if obj.empty:
        return obj, False
    w = obj.resample('W-FRI').last()
    last_close = obj.index[-1]
    today = pd.Timestamp(today or datetime.now(timezone.utc).date())
    unfinished = w.index[-1] > last_close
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
