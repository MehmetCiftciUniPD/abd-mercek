"""preferred: P/B and ROE on the common shareholders' equity (offline, figures of 2026-12)."""
import preferred as p

Q = '2026-09-30'


def test_periods():
    raw = {'quarterly': {Q: {p.EQUITY: 14502e6, p.COMMON: 9782e6}, '2026-06-30': {p.EQUITY: 5e6, p.COMMON: 5e6}},
           'annual': {'2025-12-31': {p.EQUITY: 9e6, p.PREFERRED: 2e6}, '2024-12-31': {p.EQUITY: 9e6}}}
    assert p.periods(raw) == {'quarterly': {Q: 4720.0}, 'annual': {'2025-12-31': 2.0}}


def test_common_equity_of_the_same_period():
    rec = {'quarterly': {Q: {}, '2026-06-30': {}}, 'annual': {'2025-12-31': {}}, 'preferred': {'quarterly': {Q: 4720.0}}}
    assert p.common(rec, Q, 14502.0) == 9782.0
    assert p.common(rec, '2026-06-30', 14502.0) == 14502.0 and p.common(rec, '2025-12-31', 14502.0) == 14502.0
    assert p.common(rec, Q, None) is None and p.common({}, Q, 10.0) == 10.0


def test_texts_written_before_the_correction():
    from scorecard import older_basis
    assert older_basis({'preferredShare': 0.3}, '2026-12-08T08:15:38+00:00')
    assert not older_basis({'preferredShare': 0.3}, '2026-12-25T09:00:00+00:00')
    assert not older_basis({'pb': 1.0}, '2026-12-08T08:15:38+00:00') and not older_basis(None, '2026-12-08T08:15:38+00:00')
