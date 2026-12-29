"""Option quotes: only a live two-sided quote that pins the implied volatility down is used (options@2)."""
import importlib.util
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1] / 'research'
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location('options', ROOT / 'options.py')
options = importlib.util.module_from_spec(spec)
spec.loader.exec_module(options)


def test_usable_quotes():
    o = options
    q = lambda k, b, a, iv: {'strike': k, 'bid': b, 'ask': a, 'impliedVolatility': iv}
    assert not o.usable(q(127, 0.0, 0.95, 0.369), 140.74, 25)        # TJX 2026-12-28: nobody bids
    assert not o.usable(q(570, 0.95, 8.0, 0.436), 522.51, 25)        # VRTX: 7 dollars wide
    assert o.usable(q(310, 0.5, 0.67, 0.264), 343.76, 25)            # AAPL
    assert o.usable(q(380, 0.12, 0.26, 0.209), 343.76, 25)
    assert o.usable(q(165, 6.2, 9.15, 0.515), 164.41, 25, o.MAX_ATM_ERROR)    # QCOM at the money: enough for a level
    assert not o.usable(q(165, 6.2, 9.15, 0.515), 164.41, 25)                 # not for a difference
    assert not o.usable(q(345, 7.1, 7.45, 0.0), 343.76, 25)


def test_straddle_uses_one_strike():
    q = lambda k, b: {'strike': k, 'bid': b, 'ask': b and b + 0.1, 'impliedVolatility': 0.3}
    calls, puts = pd.DataFrame([q(100.0, 3.0), q(101.0, 2.5)]), pd.DataFrame([q(100.0, 0.0), q(101.0, 3.6)])
    c, p = options.straddle(calls, puts, 100, 30)
    assert c['strike'] == p['strike'] == 101.0
    assert options.straddle(calls, puts.iloc[[0]], 100, 30) == (None, None)


def test_near_takes_the_next_quoted_strike():
    o = options
    df = pd.DataFrame([{'strike': 90.0, 'bid': 0.0, 'ask': 0.5, 'impliedVolatility': 0.6},
                       {'strike': 91.0, 'bid': 0.3, 'ask': 0.34, 'impliedVolatility': 0.3},
                       {'strike': 80.0, 'bid': 0.1, 'ask': 0.12, 'impliedVolatility': 0.35}])
    assert o.near(df, 90, 100, 30)['strike'] == 91.0
    assert o.near(df.iloc[[0]], 90, 100, 30) is None
    assert o.near(df.iloc[[2]], 90, 100, 30) is None                 # too far from the strike asked for
