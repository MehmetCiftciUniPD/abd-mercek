import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'research'))
import price_checks as pc  # noqa: E402


def frame(**cols):
    idx = pd.bdate_range('2024-01-01', periods=len(next(iter(cols.values()))))
    return pd.DataFrame(cols, index=idx, dtype=float)


def walk(n, seed, drift=0.0005):
    rng = np.random.default_rng(seed)
    return 100 * np.exp(np.cumsum(drift + 0.01 * rng.standard_normal(n)))


def test_spike_flagged_only_on_calm_market():
    a = walk(60, 1)
    a[30] = a[29] * 1.4            # bad print, undone next day
    spy = walk(60, 2)
    c = frame(A=a, SPY=spy)
    found, counts = pc.find(c)
    assert counts['spike'] == 1 and found['A'][0]['kind'] == 'spike' and found['A'][0]['d'] == c.index[30].date().isoformat()
    spy2 = spy.copy()
    spy2[30:] *= 1.08              # the market jumped the same day: not flagged
    found, counts = pc.find(frame(A=a, SPY=spy2))
    assert counts['spike'] == 0


def test_split_like_and_real_jump():
    a = walk(60, 3)
    a[40:] = a[40:] / 2            # unadjusted 2:1 split
    b = walk(60, 4)
    b[40:] = b[40:] * 1.37         # a real +37% jump on news, no split ratio
    found, counts = pc.find(frame(A=a, B=b, SPY=walk(60, 5)))
    assert counts['split_like'] == 1 and 'A' in found and 'B' not in found


def test_stale_run_and_trim():
    a = walk(60, 6)
    a[10:17] = a[10]               # seven identical closes while SPY moves
    c = frame(A=a, B=walk(60, 7), SPY=walk(60, 8))
    found, counts = pc.find(c)
    assert counts['stale'] == 1 and found['A'][0]['days'] == 7
    starts = pc.since(found, c.index)
    assert starts['A'] == c.index[17]
    t = pc.trim(c, starts)
    assert t['A'].first_valid_index() == c.index[17] and t['A'].iloc[17:].equals(c['A'].iloc[17:])
    assert t['B'].equals(c['B']) and t.attrs['trimmed'] == {'A': c.index[17].date().isoformat()}
    assert c['A'].notna().all()     # the input is not changed


def test_split_like_keeps_its_day_and_short_runs_pass():
    a = walk(60, 9)
    a[45:] = a[45:] * 3
    b = walk(60, 10)
    b[20:23] = b[20]               # three identical closes: below the five-day rule
    c = frame(A=a, B=b, SPY=walk(60, 11))
    found, _ = pc.find(c)
    assert pc.since(found, c.index) == {'A': c.index[45]}
    assert 'B' not in found
