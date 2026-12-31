"""smc.py: breaks, sweeps and zones in both directions, and which companies are read at all."""
import pandas as pd
import pytest

import smc


def rows(closes, bars=None):
    """Quiet bars of ±0.2 around the closes; `bars` {index from the end: (high, low)}."""
    days = pd.bdate_range('2026-01-02', periods=len(closes))
    out = [[d.date().isoformat(), c, c + .2, c - .2, c] for d, c in zip(days, closes)]
    for back, (high, low) in (bars or {}).items():
        out[-1 - back][2:4] = [high, low]
    return [tuple(r) for r in out]


HILL = [100.0] * 12 + [100 + i for i in range(1, 11)] + [110 - i for i in range(1, 13)] + [98 + i * .5 for i in range(1, 13)]   # a high at 110, a low at 98
SIDES = pytest.mark.parametrize('side', [1, -1])


def turned(side, bars):
    """The same path, or upside down: every sign must turn round."""
    return bars if side == 1 else [(d, 200 - o, 200 - l, 200 - h, 200 - c) for d, o, h, l, c in bars]


@SIDES
def test_a_break_has_its_age_and_whether_it_held(side):
    fresh = smc.brief(smc.analyse(turned(side, rows(HILL + [111.0]))))
    assert (fresh['last']['dir'], fresh['last']['n'], fresh['last']['held'], fresh['trend']) == (side, 0, True, side)
    later = smc.brief(smc.analyse(turned(side, rows(HILL + [111.0, 112.0, 109.0]))))
    assert later['last']['n'] == 2 and later['last']['held'] is False


@SIDES
def test_a_sweep_closes_back_inside_and_ends_with_a_break(side):
    base = HILL + [103.0] * 3
    assert 'sweep' not in smc.brief(smc.analyse(turned(side, rows(base))))
    swept = smc.brief(smc.analyse(turned(side, rows(base + [102.0, 102.5], {1: (102.2, 97.0)}))))
    assert swept['sweep'] == {'dir': side, 'n': 1}
    assert 'sweep' not in smc.brief(smc.analyse(turned(side, rows(base + [102.0, 96.0], {1: (102.2, 97.0)}))))
    assert 'sweep' not in smc.brief(smc.analyse(turned(side, rows(base + [102.0] + [102.5] * 5, {5: (102.2, 97.0)}))))   # no longer new


@SIDES
def test_a_sweep_of_a_replaced_low_ends_when_a_close_breaks_it(side):
    path, dips = HILL + [103.0] * 3 + [102.0] + [102.5] * 10, {10: (102.2, 96.0), 2: (102.7, 97.0)}
    assert smc.brief(smc.analyse(turned(side, rows(path, dips))))['sweep'] == {'dir': side, 'n': 2}
    broken = smc.analyse(turned(side, rows(path + [97.5], {k + 1: v for k, v in dips.items()})))
    assert broken['marks']['n'] > 0 and 'sweep' not in smc.brief(broken)


@SIDES
def test_the_zone_the_close_is_in(side):
    result = smc.analyse(turned(side, rows(HILL + [111.0, 112.0, 106.0, 101.0, 98.1])))
    assert smc.brief(result)['ob'] == [side] and any(z['kind'] == 'ob' and z['dir'] == side for z in result['here'])
    assert 'ob' not in smc.brief(smc.analyse(turned(side, rows(HILL + [111.0, 112.0]))))


def frames(n=100, **edit):
    """One share as prices.py stores it, and its closes; edit(bars) changes the frame."""
    days = pd.bdate_range('2026-01-02', periods=n)
    c = pd.Series([100 + (i % 7) for i in range(n)], index=days, dtype=float)
    return pd.concat({'Open': pd.DataFrame({'X': c}), 'High': pd.DataFrame({'X': c + 1}), 'Low': pd.DataFrame({'X': c - 1}), 'Close': pd.DataFrame({'X': c})}, axis=1), pd.DataFrame({'X': c}), days


def test_only_a_company_with_whole_bars_to_the_last_session_is_read():
    member = {'yahoo': 'X', 'symbol': 'X'}
    bars, closes, days = frames()
    day = days[-1].date().isoformat()
    entry, why = smc.read(bars, closes, member, day)
    assert why is None and entry['row']['trend'] in (-1, 0, 1)
    late = bars.copy(); late.iloc[-1] = float('nan')
    assert smc.read(late, closes, member, day) == (None, 'son seansın mumu yok')
    holes = bars.copy(); holes.iloc[40:44] = float('nan')
    assert smc.read(holes, closes, member, day) == (None, 'eksik mumlar var')
    assert smc.read(bars.iloc[-50:], closes, member, day)[1] == 'yeterli günlük mum yok'
    assert smc.read(bars, closes, {'yahoo': 'Y'}, day)[1] == 'fiyat yok'


def test_a_bar_that_contradicts_itself_is_not_read():
    bars, _, days = frames(5)
    bars.loc[days[2], ('High', 'X')] = 50.0
    got = smc.rows_of(*(bars[k]['X'] for k in ('Open', 'High', 'Low', 'Close')))
    assert [r[0] for r in got] == [d.date().isoformat() for d in days if d != days[2]]


def test_prices_keeps_the_last_year_of_whole_checked_bars():
    import prices
    days = pd.bdate_range('2024-01-01', '2026-01-30')
    one = pd.DataFrame({'X': 10.0, 'Y': 20.0}, index=days)
    high = one.copy(); high.loc[days[-2], 'X'] = float('nan')
    checked = one.copy(); checked.loc[days[:-20], 'Y'] = float('nan')     # the price check cut Y's earlier days
    bars = prices.daily_bars({'Open': one, 'High': high, 'Low': one}, one, checked)
    assert bars.index[0] > days[-1] - pd.Timedelta(days=401) and bars['Close']['Y'].notna().sum() == 20
    assert bars.loc[days[-2]].xs('X', level=1).isna().all() and bars['Close'].loc[days[-1], 'X'] == 10


def test_a_bar_from_the_closing_quote_is_read_without_its_open():
    # 2026-12-30: Yahoo's newest bar had no prices; the close came from the quote, but the reading stayed a session behind.
    import prices
    bars, closes, days = frames()
    member, day, last = {'yahoo': 'X'}, days[-1].date().isoformat(), days[-1]
    ohl, raw = {k: bars[k].copy() for k in ('Open', 'High', 'Low')}, bars['Close'].copy()
    full = prices.daily_bars(ohl, raw, closes)
    price, hi, lo = (float(f.at[last, 'X']) for f in (raw, ohl['High'], ohl['Low']))
    for f in (*ohl.values(), raw):
        f.loc[last] = float('nan')
    quoted = {'date': day, 'ranges': {'X': (price, hi, lo)}}
    got = prices.daily_bars(*prices.quote_bars(ohl, raw, quoted), closes)
    assert quoted == {'date': day} and pd.isna(raw.at[last, 'X'])                   # not stored; the input is not changed
    assert smc.read(got, closes, member, day) == smc.read(full, closes, member, day) and smc.read(got, closes, member, day)[0]
    wrong = prices.quote_bars(ohl, raw, {'ranges': {'X': (price, lo, lo * 0.9)}})    # a close above the day's high: not taken
    assert smc.read(prices.daily_bars(*wrong, closes), closes, member, day)[1] == 'son seansın mumu yok'


def test_a_price_kept_from_an_earlier_session_gets_no_later_reading(monkeypatch, tmp_path):
    bars, closes, days = frames()
    day, saved = days[-1].date().isoformat(), {}
    bars, closes = (pd.concat([f, f.rename(columns={'X': 'Y'})], axis=1) for f in (bars, closes))
    docs = {'universe.json': {'members': [{'symbol': s, 'yahoo': s} for s in 'XY']},
            'prices.json': {'asOf': day, 'companies': {'X': {'date': day}, 'Y': {'date': days[-2].date().isoformat()}}}}
    bars.to_pickle(tmp_path / 'b.pkl'); closes.to_pickle(tmp_path / 'c.pkl')
    for name, value in {'load': docs.get, 'BARS': tmp_path / 'b.pkl', 'CLOSE': tmp_path / 'c.pkl', 'save': lambda n, d: saved.update(d)}.items():
        monkeypatch.setattr(smc, name, value)
    smc.main()
    assert list(saved['companies']) == ['X'] and saved['gaps'] == {'Y': 'son seansın kapanışı yok'} and saved['asOf'] == day
