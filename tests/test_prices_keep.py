"""prices.keep_history: a history Yahoo dropped is kept from the previous run, never filled."""
import numpy as np
import pandas as pd

import prices


def frames():
    days = pd.bdate_range('2025-01-01', periods=400)
    old = pd.DataFrame({'A': np.linspace(10, 20, 399), 'B': np.linspace(5, 6, 400)[:399]}, index=days[:399])
    new = pd.DataFrame({'A': np.nan, 'B': np.linspace(5, 6, 400)}, index=days)
    return old, new, days


def test_dropped_history_is_kept_and_a_matching_new_close_appended():
    old, new, days = frames()
    new.loc[days[398:], 'A'] = [old['A'].iloc[-1] * 1.002, 21.0]   # Yahoo returns two closes; day 398 matches
    out, kept = prices.keep_history(new, old)
    assert out['A'].iloc[:399].equals(old['A']) and out['A'].iloc[-1] == 21.0
    assert kept == [{'ticker': 'A', 'previous': 399, 'returned': 2, 'last': days[-1].date().isoformat(), 'appended': True}]
    assert out['B'].equals(new['B'])                         # full history: untouched


def test_mismatched_new_close_is_not_spliced_and_nothing_is_filled():
    old, new, days = frames()
    new.loc[days[398:], 'A'] = [old['A'].iloc[-1] * 1.2, 30.0]     # rescaled or another security: no splice
    out, kept = prices.keep_history(new, old)
    assert out['A'].iloc[:399].equals(old['A']) and np.isnan(out['A'].iloc[-1])
    assert kept[0]['appended'] is False and kept[0]['last'] == days[398].date().isoformat()


def test_short_previous_series_and_first_run_are_left_alone():
    old, new, days = frames()
    out, kept = prices.keep_history(new, old.iloc[-100:])     # fewer than KEEP_MIN previous closes
    assert kept == [] and out.equals(new)
    assert prices.keep_history(new, None) == (new, [])


def test_a_series_cut_by_the_price_checks_is_not_restored():
    old, new, days = frames()
    raw = new.copy()
    raw['A'] = list(old['A']) + [old['A'].iloc[-1]]            # Yahoo returned the full history ...
    new = raw.copy()
    new.loc[new.index < days[399], 'A'] = np.nan                # ... and price_checks cut it before the last day
    new.attrs['trimmed'] = {'A': days[399].date().isoformat()}
    out, kept = prices.keep_history(new, old, raw.notna().sum())
    assert kept == [] and out['A'].equals(new['A'])
    del new.attrs['trimmed']                                    # judged on the raw count too: still not a drop
    assert prices.keep_history(new, old, raw.notna().sum())[1] == []


def test_a_kept_series_that_cannot_be_extended_expires():
    old, new, days = frames()
    new.loc[days[-1], 'A'] = 99.0                               # only a later close: no common day
    assert prices.keep_history(new, old)[1][0]['appended'] is False   # 1 later session: kept
    _, fresh, _ = frames()
    longer = fresh.reindex(pd.bdate_range(days[0], periods=400 + prices.MAX_STALE))
    longer.loc[longer.index[-1], 'A'] = 99.0
    out, kept = prices.keep_history(longer, old)
    assert kept == [] and out['A'].dropna().tolist() == [99.0]


def test_unpriced_bars_reports_sessions_most_members_lack_and_fills_nothing():
    # 2026-12-15: Yahoo's daily bar had volume but no prices; the newest close stays 12-14.
    idx = pd.to_datetime(['2026-12-11', '2026-12-14', '2026-12-15'])
    close = pd.DataFrame({'AAPL': [338.65, 332.67, np.nan], 'MSFT': [439.91, 428.19, np.nan],
                          'NVDA': [180.0, 178.0, np.nan], 'SPY': [705.29, 697.43, 690.0]}, index=idx)
    members = ['AAPL', 'MSFT', 'NVDA', 'GONE']                 # GONE: no column; SPY is a benchmark, not counted
    assert prices.unpriced_bars(close, members) == [{'date': '2026-12-15', 'priced': 0, 'members': 3}]
    assert close[['AAPL', 'MSFT', 'NVDA']].iloc[-1].isna().all()        # nothing was filled
    close.loc[pd.Timestamp('2026-12-15'), 'AAPL'] = 335.0              # a partial bar: still reported
    assert prices.unpriced_bars(close, members)[0]['priced'] == 1
    close.loc[pd.Timestamp('2026-12-16')] = [336.0, 430.0, 179.0, 692.0]   # the next day priced: the hole stays listed
    assert [b['date'] for b in prices.unpriced_bars(close, members)] == ['2026-12-15']
    assert prices.unpriced_bars(close.iloc[:2], members) == [] and prices.unpriced_bars(close, ['X']) == []


def test_a_fresh_unpriced_newest_bar_stops_the_run_and_an_old_one_does_not():
    from datetime import datetime, timezone
    idx = pd.to_datetime(['2026-12-14', '2026-12-15', '2026-12-16'])
    close = pd.DataFrame({'AAPL': [332.0, 330.0, np.nan], 'MSFT': [428.0, 427.0, np.nan],
                          'SPY': [697.0, 690.0, 688.0]}, index=idx)
    at = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    # 2026-12-17 01:30 UTC is 4.5 h after the 12-16 close (21:00 UTC): retry
    assert prices.fresh_unpriced(close, ['AAPL', 'MSFT'], now=at('2026-12-17T01:30')) == '2026-12-16'
    # 15 h after the close: report only, the run goes on
    assert prices.fresh_unpriced(close, ['AAPL', 'MSFT'], now=at('2026-12-17T12:00')) is None
    # priced newest bar, an unpriced older one: no stop
    ok = close.copy(); ok.loc[pd.Timestamp('2026-12-16'), ['AAPL', 'MSFT']] = [331.0, 426.0]
    ok.loc[pd.Timestamp('2026-12-15'), ['AAPL', 'MSFT']] = np.nan
    assert prices.fresh_unpriced(ok, ['AAPL', 'MSFT'], now=at('2026-12-17T01:30')) is None
    # summer time: 16:00 New York is 20:00 UTC
    summer = close.rename(index={idx[-1]: pd.Timestamp('2026-07-16')})
    assert prices.fresh_unpriced(summer, ['AAPL', 'MSFT'], now=at('2026-07-17T08:59')) == '2026-07-16'
    assert prices.fresh_unpriced(summer, ['AAPL', 'MSFT'], now=at('2026-07-17T09:01')) is None
    assert prices.fresh_unpriced(close.iloc[:0], ['AAPL']) is None


def test_a_session_yahoo_has_not_posted_yet_stops_the_run_only_while_it_can_be_retried():
    from datetime import datetime, timezone
    at = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    upto = lambda day: pd.DataFrame({'AAPL': [1.0, 2.0]}, index=pd.to_datetime(['2026-12-10', day]))
    # Tuesday 2026-12-22 closed at 21:00 UTC; the download still ends on Monday
    assert prices.missing_session(upto('2026-12-21'), at('2026-12-22T23:30')) == '2026-12-22'
    assert prices.missing_session(upto('2026-12-21'), at('2026-12-23T04:00')) == '2026-12-22'
    assert prices.missing_session(upto('2026-12-22'), at('2026-12-23T04:00')) is None
    assert prices.missing_session(upto('2026-12-21'), at('2026-12-23T10:30')) is None      # 13.5 h later: go on, report it
    assert prices.missing_session(upto('2026-12-21'), at('2026-12-22T19:00')) is None      # before the close
    # Christmas (Friday) and the weekend have no session; Saturday morning's runs are not stopped
    assert prices.missing_session(upto('2026-12-24'), at('2026-12-25T23:30')) is None
    assert prices.missing_session(upto('2026-12-18'), at('2026-12-20T06:41')) is None
    assert prices.missing_session(upto('2026-12-18'), at('2026-12-19T06:41')) is None
    assert prices.missing_session(upto('2026-12-17'), at('2026-12-19T06:41')) == '2026-12-18'
    assert prices.missing_session(None) is None and prices.missing_session(upto('2026-12-21').iloc[:0]) is None


def test_the_two_closure_calendars_agree():
    import re
    from pathlib import Path
    page = (Path(__file__).resolve().parents[1] / 'site' / 'page.html').read_text(encoding='utf-8')
    block = re.search(r'const NYSE_CLOSED = new Set\(\[(.*?)\]\)', page, re.S).group(1)
    assert set(re.findall(r"'(\d{4}-\d\d-\d\d)'", block)) == prices.NYSE_CLOSED


def test_sessions_without_a_bar_are_listed():
    from datetime import datetime, timezone
    at = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    days = [d for d in pd.bdate_range('2026-12-01', '2026-12-24')]
    frame = lambda ds: pd.DataFrame({'AAPL': [1.0] * len(ds)}, index=pd.DatetimeIndex(ds))
    # Christmas is no gap; a hole in the middle and a missing newest session are
    assert prices.absent_sessions(frame(days), at('2026-12-26T12:00')) == []
    holes = [d for d in days if d.day not in (16, 24)]
    assert prices.absent_sessions(frame(holes), at('2026-12-26T12:00')) == ['2026-12-16', '2026-12-24']
    assert prices.absent_sessions(frame(holes), at('2026-12-24T18:00')) == ['2026-12-16']      # the 24th is not over yet
    assert prices.absent_sessions(frame(days[-3:]), at('2026-12-26T12:00')) == []              # nothing before the download
    assert prices.absent_sessions(None) == []


def test_the_newest_unpriced_bar_takes_yahoos_own_closing_quote_and_nothing_else():
    from datetime import datetime, date
    from zoneinfo import ZoneInfo
    ts = lambda s: datetime.fromisoformat(s).replace(tzinfo=ZoneInfo('America/New_York')).timestamp()
    day = date(2026, 12, 22)
    q = {'price': 341.54, 'time': ts('2026-12-22T16:00:02'), 'date': day, 'dividend': 0.0, 'split': 0.0, 'prevClose': 342.0, 'prevAdj': 342.0}
    assert prices.quote_close(q, day) == 341.54
    for bad in ({'time': ts('2026-12-22T15:59:58')}, {'time': ts('2026-12-23T16:00')}, {'price': None}, {'price': 0}, {'time': None}, {'split': 2.0},
                {'date': date(2026, 12, 21)}, {'prevClose': None}, {'price': 171.0}, {'price': 684.0}):   # another day's row; 2:1 and 1:2 not reported
        assert prices.quote_close({**q, **bad}, day) is None
    assert prices.quote_close(None, day) is None
    # ex-dividend: only when the session before is already adjusted for it
    assert prices.quote_close({**q, 'dividend': 1.0}, day) is None
    assert prices.quote_close({**q, 'dividend': 1.0, 'prevAdj': 341.0}, day) == 341.54
    # ... also when only the other source knows the ex-dividend date (Yahoo sends no dividend with an unpriced bar)
    assert prices.quote_close(q, day, ex=True) is None
    assert prices.quote_close({**q, 'dividend': 1.0, 'prevAdj': 341.0}, day, ex=True) == 341.54
    # half day: 13:00
    eve = {**q, 'date': date(2026, 12, 24), 'time': ts('2026-12-24T13:00:01')}
    assert prices.quote_close(eve, date(2026, 12, 24)) == 341.54 and prices.close_time(date(2026, 11, 27)) == (13, 0)
    assert prices.close_time(date(2026, 11, 20)) == (16, 0)

    idx = pd.to_datetime(['2026-12-18', '2026-12-21', '2026-12-22'])
    close = pd.DataFrame({'A': [1.0, 2.0, np.nan], 'B': [1.0, 2.0, np.nan], 'C': [1.0, 2.0, 3.0], 'D': [np.nan] * 3, 'E': [1.0, 2.0, np.nan], 'F': [1.0, 2.0, np.nan]}, index=idx)
    asked = []
    def fetch(s):
        asked.append(s)
        return {**q, 'price': 2.5, 'prevClose': 2.0, 'prevAdj': 2.0, 'high': 2.6, 'low': 1.9} if s != 'B' else None
    known = lambda syms, d: {'A': False, 'B': False, 'E': True}   # F: not known to the other source
    out, info = prices.price_newest_bar(close, ['A', 'B', 'D'], fetch, known)
    assert out.at[idx[-1], 'A'] == 2.5 and np.isnan(out.at[idx[-1], 'B']) and out.at[idx[-1], 'C'] == 3.0
    assert info == {'date': '2026-12-22', 'priced': 1, 'exDividend': ['E'], 'missing': ['B', 'F'], 'ranges': {'A': (2.5, 2.6, 1.9)}} and sorted(asked) == ['A', 'B', 'E']
    assert out.loc[idx[-1], ['E', 'F']].isna().all()
    same, none = prices.price_newest_bar(close, ['A', 'B', 'D'], fetch, lambda *a: None)
    assert none is None and same.equals(close), 'no ex-dividend dates: nothing is filled, the run stops and retries'
    assert np.isnan(close.at[idx[-1], 'A']), 'the input is not changed'
    # a priced newest bar: Yahoo's quotes are not asked for; an older hole is left alone
    ok = close.copy(); ok.loc[idx[-1], ['A', 'B']] = 2.0; ok.loc[idx[1], ['A', 'B']] = np.nan
    same, none = prices.price_newest_bar(ok, ['A', 'B'], lambda s: 1 / 0, known)
    assert none is None and same.equals(ok)


def test_fetch_quote_reads_the_metadata_and_the_days_events(monkeypatch):
    from datetime import date
    idx = pd.DatetimeIndex(['2026-12-21', '2026-12-22'], tz='America/New_York')
    class T:
        def __init__(self, sym):
            self.history_metadata = {'regularMarketPrice': 99.0, 'regularMarketTime': pd.Timestamp('2026-12-22 16:00:01', tz='America/New_York')}
        def history(self, **k):
            return pd.DataFrame({'Close': [100.0, np.nan], 'Adj Close': [99.5, np.nan], 'Dividends': [0.0, 0.5], 'Stock Splits': [0.0, 0.0]}, index=idx)
    monkeypatch.setattr(prices.yf, 'Ticker', T)
    q = prices.fetch_quote('X')
    assert (q['price'], q['dividend'], q['split'], q['prevClose'], q['prevAdj']) == (99.0, 0.5, 0.0, 100.0, 99.5)
    assert prices.quote_close(q, date(2026, 12, 22)) == 99.0


def test_a_share_without_the_newest_close_has_no_change_for_that_day():
    out = {'A': {'date': '2026-12-22', 'd1': 0.01}, 'APH': {'date': '2026-12-21', 'd1': 0.0075, 'close': 79.21}}
    prices.drop_old_day_change(out)
    assert out == {'A': {'date': '2026-12-22', 'd1': 0.01}, 'APH': {'date': '2026-12-21', 'd1': None, 'close': 79.21}}
    prices.drop_old_day_change({})


def test_ex_dividends_reads_both_dates_and_gives_none_on_failure():
    from datetime import date
    t = pd.Timestamp('2026-12-22 11:59').timestamp()
    answer = {'data': [{'s': 'NYSE:APH', 'd': [t, None]}, {'s': 'NYSE:BRK.B', 'd': [None, None]}, {'s': 'NASDAQ:CINF', 'd': [None, t + 86400]}]}
    asked = {}
    got = prices.ex_dividends(['APH', 'BRK-B', 'CINF', 'ZZZ'], date(2026, 12, 22), lambda b: asked.update(b) or answer)
    assert got == {'APH': True, 'BRK-B': False, 'CINF': False} and 'NYSE:BRK.B' in asked['symbols']['tickers']
    assert prices.ex_dividends(['APH'], date(2026, 12, 23), lambda b: {'data': []}) == {}
    assert prices.ex_dividends(['APH'], date(2026, 12, 22), lambda b: {'error': 'x'}) is None
