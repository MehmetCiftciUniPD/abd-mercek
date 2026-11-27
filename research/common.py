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


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load(name, default=None):
    path = DATA / name
    if not path.exists():
        return default
    return json.loads(path.read_text())


def save(name, obj, indent=None):
    DATA.mkdir(exist_ok=True)
    tmp = DATA / (name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=indent, separators=None if indent else (',', ':')))
    tmp.replace(DATA / name)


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
