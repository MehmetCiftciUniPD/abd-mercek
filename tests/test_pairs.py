"""Pair screen helpers: next-close fills, costs, hedge stability, research labels."""
import importlib.util
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location('pairs', Path(__file__).resolve().parents[1] / 'research' / 'pairs.py')
pairs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pairs)


def test_signal_fills_at_the_next_close_not_the_signal_close():
    # z jumps above 2 at t=1; the spread falls 0.05 at t=2 and 0.05 at t=3, then z is back near 0.
    z = np.array([0.0, 2.5, 1.0, 0.2, 0.0])
    de = np.array([0.0, 0.0, -0.05, -0.05, 0.0])
    r = pairs.oos_trade(z, de, beta=1.0, cost=0.0, borrow=0.0)
    # Short spread filled at close 2: earns only the move from 2 to 3 (+0.05), not the 1->2 move.
    assert abs(r['gross'] * 2 - 0.05) < 1e-12 and r['trades'] == 1


def test_costs_and_borrow_reduce_the_return():
    z = np.array([0.0, -2.5, -1.0, -0.2, 0.0])
    de = np.array([0.0, 0.0, 0.0, 0.0, 0.0])
    r = pairs.oos_trade(z, de, beta=2.0, cost=0.001, borrow=0.0252)
    # entry and exit: 2 x 0.001 x (1 + 2); long spread shorts 2 units of B for the days held; per unit gross (3).
    held = r['days']
    expect = -(2 * 0.001 * 3 + held * 0.0252 / 252 * 2) / 3
    assert abs(r['net'] - expect) < 1e-12 and r['gross'] == 0


def test_hedge_stability_and_labels():
    rng = np.random.default_rng(0)
    b = np.cumsum(rng.normal(0, 0.01, 400))
    a_stable = 0.5 + 1.0 * b + rng.normal(0, 0.002, 400)
    betas, drift = pairs.hedge_stability(a_stable, b)
    assert drift < 0.1
    a_shift = np.r_[1.0 * b[:200], 2.0 * b[200:]] + rng.normal(0, 0.002, 400)
    assert pairs.hedge_stability(a_shift, b)[1] > 0.5
    assert pairs.label('exploratory', {'meanReverting': True}, True) == 'Exploratory'
    assert pairs.label('tested', {'meanReverting': False}, True) == 'In-sample tested'
    assert pairs.label('tested', {'meanReverting': True}, False) == 'Out-of-sample tested'
    assert pairs.label('tested', {'meanReverting': True}, True) == 'Robustness tested'


def test_a_jump_through_the_mean_closes_the_position():
    # Short at z 2.5, then the spread falls through the whole band in one session: the trade is over.
    z = np.array([0.0, 2.5, 2.4, -1.0, -1.2, -1.5, -1.6])
    r = pairs.oos_trade(z, np.r_[0.0, np.diff(z)] * 0.01, 1.0, cost=0.0, borrow=0.0)
    assert r['trades'] == 1 and r['days'] == 2                       # filled at the third close, closed at the fifth
