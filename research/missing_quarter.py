"""The one quarter Yahoo leaves out between two it gives.

For about fifty companies (2026-12: AMZN, BAC, ABT, BA...) the quarterly statements jump from March to September: June
is not there, no trailing year can be added up and every ratio fell back to the last fiscal year (BA: P/E 67.5 on 2025,
17.5 on the four quarters to September). Yahoo's own trailing-twelve-month statement does include it, so the missing
quarter is that total less the other three. Nothing is estimated, and nothing is used unproven (36 other companies: the
total equals the four quarters in 33, not in the rest):

- cash flow: the quarter's change in cash, with the currency effect, must equal the opening cash of the quarter after it
  less the closing cash of the quarter before it;
- income: its net income must equal the net income the cash flow statement of the same quarter starts with.

A statement that fails, or cannot be checked, stays without the quarter. Per-share figures, share counts and rates are
not sums and are never derived, nor is the balance sheet; where Yahoo gives such a row for the quarter, it is kept. The record lists the quarter under `derivedQuarter`.
"""
import calendar
from datetime import date

NET, WHOLE, GROUP = 'Net Income Common Stockholders', 'Net Income Including Noncontrolling Interests', 'Net Income'
START, OPERATING = 'Net Income From Continuing Operations', 'Operating Cash Flow'
CHANGE, FX, OPEN, CLOSE = 'Changes In Cash', 'Effect Of Exchange Rate Changes', 'Beginning Cash Position', 'End Cash Position'
FLOWS = (OPERATING, 'Investing Cash Flow', 'Financing Cash Flow')
NOT_SUMS = ('EPS', 'Average Shares', 'Tax Rate', 'Cash Position')
NEAR = 20            # days a quarter's end may be off the calendar step (52/53-week years)


def back(day, months):
    """The month end `months` before the ISO date `day`."""
    y, m = divmod(int(day[:4]) * 12 + int(day[5:7]) - 1 - months, 12)
    return date(y, m + 1, calendar.monthrange(y, m + 1)[1])


def window(quarterly, key):
    """[newest, -3, -6, -9 months]: the period of each that has `key`, None for the one that has not. None when it is
    not exactly one inner or oldest quarter that is missing."""
    have = sorted((p for p, rows in quarterly.items() if rows.get(key) is not None), reverse=True)
    if not have:
        return None
    out = [have[0]]
    for months in (3, 6, 9):
        want = back(have[0], months)
        out.append(next((p for p in have[1:] if abs((date.fromisoformat(p) - want).days) <= NEAR), None))
    return out if out.count(None) == 1 else None


def gap(quarterly):
    """Whether one of the last four quarters lacks its income or its cash flow (then the trailing year is fetched)."""
    return any(window(quarterly, k) is not None for k in (NET, OPERATING))


def equal(a, b, size):
    return a is not None and b is not None and abs(a - b) <= max(1.5e6, 0.001 * abs(size))


def rest(total, others):
    """Every summable row of the total that all three other quarters have, less those three."""
    return {k: v - sum(rows[k] for rows in others) for k, v in total.items()
            if v is not None and not any(x in k for x in NOT_SUMS) and all(rows.get(k) is not None for rows in others)}


def fill(raw):
    """(raw with the missing quarter added where it is proven, {period: ['cash', 'income']}); raw is not changed."""
    quarterly, trailing = raw.get('quarterly') or {}, raw.get('trailing') or {}
    if not trailing:
        return raw, {}
    out, added = dict(quarterly), {}

    def derive(key, rows):
        spots = window(quarterly, key)
        if not spots or not rows or trailing.get('end') != spots[0]:
            return None
        i = spots.index(None)
        want = back(spots[0], 3 * i)
        day = next((p for p in quarterly if abs((date.fromisoformat(p) - want).days) <= NEAR), want.isoformat())
        return i, spots, day, rest(rows, [quarterly[p] for p in spots if p])

    found = derive(OPERATING, trailing.get('cash'))
    if found:
        i, spots, day, rows = found
        older = spots[i + 1] if i < 3 else next((p for p in quarterly if abs((date.fromisoformat(p) - back(spots[0], 12)).days) <= NEAR), None)
        opening, closing = quarterly[spots[i - 1]].get(OPEN), (quarterly.get(older) or {}).get(CLOSE)
        change = rows[CHANGE] if rows.get(CHANGE) is not None else sum(rows[k] for k in FLOWS) if all(k in rows for k in FLOWS) else None
        if None not in (opening, closing, change) and equal(change + (rows.get(FX) or 0), opening - closing, max(opening, closing)):
            out[day] = {**rows, **{k: v for k, v in (out.get(day) or {}).items() if v is not None}}
            added.setdefault(day, []).append('cash')
    found = derive(NET, trailing.get('income'))
    if found:
        i, spots, day, rows = found
        start = (out.get(day) or {}).get(START)      # before or after the outside owners' part (BNY)
        if rows.get(NET) is not None and any(equal(rows.get(k), start, start or 0) for k in (WHOLE, GROUP)):
            out[day] = {**rows, **{k: v for k, v in (out.get(day) or {}).items() if v is not None}}
            added.setdefault(day, []).append('income')
    return ({**raw, 'quarterly': out}, added) if added else (raw, {})
