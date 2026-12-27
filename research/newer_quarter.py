"""The quarter a company has reported while Yahoo's statements still end a quarter earlier.

Yahoo fills its statement tables weeks after its summary figures. In late December 2026 the tables of 126 companies (NVDA,
WMT, AVGO, COST, ORCL) ended in July or August although the next quarter was out, and KR showed a P/E of 37.4 with a
1,320 million loss of the autumn before in it, 14.0 on the four quarters to November. For such a quarter Yahoo already gives
the revenue, the diluted EPS and share count, and the net income of the trailing twelve months (netIncomeToCommon).

The P/E uses that trailing net income only when the parts agree: the trailing figure less the three
quarters of the tables must equal the new quarter's EPS times its shares. Nothing else moves: margins, returns, debt and cash
flow need the full statements and stay on the older quarter, and the page says so. The record holds
`newerQuarter`: {'end', 'netIncome', 'revenue', 'ttmNetIncome'} in millions, or only {'end'} when the company has reported
(Yahoo's mostRecentQuarter) but the figures are not there or do not agree; then the P/E stays and the page says it is older.
"""
from datetime import date, datetime, timezone

EPS, SHARES, REVENUE = 'Diluted EPS', 'Diluted Average Shares', 'Total Revenue'
STEP = (80, 105)       # days between the ends of two quarters
CLOSE = 0.05           # of the quarter's profit, or
ROUNDING = 0.0051      # an EPS is given to a cent


def reported(info, newest):
    """End of the quarter Yahoo's summary is on, when it is a quarter or more past the tables' newest; else None."""
    stamp = info.get('mostRecentQuarter')
    if not isinstance(stamp, (int, float)):
        return None
    day = datetime.fromtimestamp(stamp, timezone.utc).date()
    return day.isoformat() if (day - date.fromisoformat(newest)).days >= 45 else None


def find(raw, quarterly):
    """quarterly: the normalized quarters (fundamentals.py). None when nothing newer is out."""
    known = [p for p, v in quarterly.items() if v.get('netIncome') is not None]
    if not known:
        return None
    out = confirmed(raw, quarterly)
    later = reported(raw.get('info') or {}, max(known))
    return out or ({'end': later} if later else None)


def without(raw, quarterly):
    """raw without the quarters newer than the tables: Yahoo gives those only revenue and EPS, and such a column would take
    a place among the last four quarters wherever they are counted (CPB, DOX lost their note on one-off items)."""
    newest = max(quarterly, default=None)
    if newest is None:
        return raw
    return {**raw, 'quarterly': {p: rows for p, rows in (raw.get('quarterly') or {}).items() if p <= newest}}


def confirmed(raw, quarterly):
    trailing = (raw.get('info') or {}).get('netIncomeToCommon')
    known = sorted((p for p, v in quarterly.items() if v.get('netIncome') is not None), reverse=True)[:3]
    if trailing is None or len(known) < 3 or (date.fromisoformat(known[0]) - date.fromisoformat(known[2])).days > 200:
        return None
    end = next((p for p, rows in (raw.get('quarterly') or {}).items() if rows.get(EPS) is not None and rows.get(SHARES)
                and STEP[0] <= (date.fromisoformat(p) - date.fromisoformat(known[0])).days <= STEP[1]), None)
    if not end:
        return None
    rows = raw['quarterly'][end]
    profit = trailing / 1e6 - sum(quarterly[p]['netIncome'] for p in known)
    shares = rows[SHARES] / 1e6
    if abs(profit - rows[EPS] * shares) > max(CLOSE * abs(profit), ROUNDING * shares, 1.0):
        return None
    return {'end': end, 'netIncome': round(profit, 1), 'revenue': None if rows.get(REVENUE) is None else round(rows[REVENUE] / 1e6, 1),
            'ttmNetIncome': round(trailing / 1e6, 1)}
