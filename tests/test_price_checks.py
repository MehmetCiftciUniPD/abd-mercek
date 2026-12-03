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
    assert pc.since(found, c.index) == {}                      # no split record known: reported, not cut
    found, _ = pc.find(c, {'A': {c.index[45].date().isoformat()}})
    assert pc.since(found, c.index) == {'A': c.index[45]}
    assert 'B' not in found


def test_stale_tail_extends_to_listing():
    a = walk(80, 12)
    a[10:17] = a[10]               # long run
    a[20:22] = a[20]               # short repeats that follow (two, then three equal closes)
    a[27:30] = a[27]
    a[60:62] = a[60]               # a lone repeat far later is not part of the stretch
    c = frame(A=a, SPY=walk(80, 13))
    found, _ = pc.find(c)
    x = found['A'][0]
    assert x['to'] == c.index[29].date().isoformat() and x['repeatsAfter'] == 3
    assert pc.since(found, c.index)['A'] == c.index[30]


def test_unrecorded_split_like_jump_is_not_cut(tmp_path, monkeypatch):
    a = walk(300, 14)
    a[200:] *= 0.5                 # a real -50% crash looks like a 1:2 ratio
    c = frame(A=a, SPY=walk(300, 15))
    found, _ = pc.find(c, {'A': set()})
    assert found['A'][0]['recorded'] is False and pc.since(found, c.index) == {}
    found, _ = pc.find(c)          # lookup failed: unknown, not cut either
    assert found['A'][0]['recorded'] is None and pc.since(found, c.index) == {}
    found, _ = pc.find(c, {'A': {c.index[200].date().isoformat()}})
    assert pc.since(found, c.index) == {'A': c.index[200]}
    monkeypatch.setattr(pc, 'save', lambda name, obj: (tmp_path / name).write_text(__import__('json').dumps(obj)))
    t = pc.check(c, lookup=lambda ts: {'A': set()})
    assert t['A'].equals(c['A'])
    doc = __import__('json').loads((tmp_path / 'price-anomalies.json').read_text())
    assert doc['companies']['A']['cut'] is False


def test_spike_on_a_volatile_share_or_heavy_volume_is_real():
    rng = np.random.default_rng(11)
    wild = 100 * np.exp(np.cumsum(0.07 * rng.standard_normal(90)))   # 7% daily moves, like a small-cap biotech
    wild[70] = wild[69] * 1.30                                        # +30% and back: only ~4 sd for this share
    calm = walk(90, 12)
    calm[70] = calm[69] * 1.30                                        # the same move on a 1% share: a bad print
    c = frame(W=wild, C=calm, SPY=walk(90, 13))
    found, _ = pc.find(c)
    assert 'W' not in found and found['C'][0]['kind'] == 'spike'
    vol = pd.DataFrame(1e6, index=c.index, columns=c.columns)
    vol.iloc[70, vol.columns.get_loc('C')] = 8e6                      # heavy trading (8x) that day: a real move
    found, _ = pc.find(c, volume=vol)
    assert 'C' not in found
    vol.iloc[70, vol.columns.get_loc('C')] = 3.5e6                    # quarterly-expiry volume (3.5x): still a bad print
    found, _ = pc.find(c, volume=vol)
    assert found['C'][0]['kind'] == 'spike'


def test_second_bad_print_and_new_listing_are_flagged():
    a = walk(120, 21)
    a[60] = a[59] * 1.40                       # first bad print
    a[75] = a[74] * 1.30                       # a second one 15 sessions later must not hide behind it
    b = np.full(120, np.nan)
    b[110:] = walk(10, 22)                     # listed ten sessions ago: scale unknown, still checked
    b[114] = b[113] * 1.35
    found, _ = pc.find(frame(A=a, B=b, SPY=walk(120, 23)))
    assert [x['d'] for x in found['A'] if x['kind'] == 'spike'] == [frame(A=a).index[60].date().isoformat(), frame(A=a).index[75].date().isoformat()]
    assert found['B'][0]['kind'] == 'spike'


def test_pinned_price_needs_real_varying_volume():
    a = walk(100, 31)
    a[80:90] = a[80]                           # ten identical closes while SPY moves
    c = frame(A=a, SPY=walk(100, 32))
    vol = pd.DataFrame(1e6, index=c.index, columns=c.columns) * (1 + 0.1 * np.random.default_rng(3).random((100, 2)))
    found, _ = pc.find(c, volume=vol)          # traded at about the usual volume: a takeover price, kept
    assert 'A' not in found
    v2 = vol.copy(); v2.iloc[80:90, 0] = 9e5   # the same volume repeated every day: a duplicated row
    found, _ = pc.find(c, volume=v2)
    assert found['A'][0]['kind'] == 'stale'
    v3 = vol.copy(); v3.iloc[80:90, 0] *= 0.3  # thin trading: carried forward
    found, _ = pc.find(c, volume=v3)
    assert found['A'][0]['kind'] == 'stale'
