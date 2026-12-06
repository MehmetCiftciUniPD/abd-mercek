"""Point-in-time S&P 500 membership, so backtests use the members of each date.

Sources (Wikipedia, "List of S&P 500 companies", CC BY-SA):
- Today's constituents with the date each was added: data/universe.json (universe.py).
- The dated changes table ("Selected changes to the list of S&P 500 components"). The
  article dropped that table on 2026-08-11, so it is read from the last revision that
  has it (REVISION below), together with that revision's constituents table.
- Names removed after that revision are the ones in the revision's constituents table
  but not in today's; their removal day is not published in either table, so they
  count as members up to today (stated in the output). Their addition date comes from
  the revision's constituents table.

Ticker or name changes (reason "changed its ticker symbol", "renamed") are not index
changes: the company keeps its membership under the new symbol and is not a departed name.

Membership at day t:
- a current member, if it was added on or before t;
- a name that is no longer a member, if its first index event after t is a removal
  (it was in the index at t), or, for a name removed after the revision, if it was
  added on or before t.

Prices for names that left the index are downloaded from Yahoo where Yahoo still has
them (`--prices`, .cache/departed.pkl); many acquired companies have no data left, and
that coverage is reported, never filled in.

Writes data/membership.json. The revision is fetched once and kept in the output, so a
normal run makes no Wikipedia request (`--refresh` re-reads it).
"""
import argparse
import re
import urllib.request
from datetime import date, datetime

from common import CACHE, drop_unfinished, load, now_iso, save
import contract

REVISION = 1368675864            # 2026-08-10, last revision with the changes table
URL = f'https://en.wikipedia.org/w/index.php?title=List_of_S%26P_500_companies&oldid={REVISION}'
UA = {'User-Agent': 'MercekResearch/1.0 (static research site; low-volume)'}
SINCE = date(2018, 1, 1)         # changes before this cannot affect the backtest window
DEPARTED = CACHE / 'departed.pkl'
DEPARTED_VOLUME = CACHE / 'departed-dollar-volume.pkl'


def yahoo(sym):
    return sym.strip().replace('.', '-')


def text(el):
    return re.sub(r'\[\d+\]', '', ' '.join(el.text_content().split())).strip()


def parse_revision(html):
    """(changes, constituents) from the revision's HTML. changes: date, added, removed, reason."""
    import lxml.html
    doc = lxml.html.fromstring(html)
    changes = []
    for row in doc.xpath('//table[@id="changes"]//tr'):
        cells = [text(c) for c in row.xpath('./td')]
        if len(cells) != 6:
            continue
        day = datetime.strptime(cells[0], '%B %d, %Y').date()
        changes.append({'date': day.isoformat(), 'added': cells[1] or None, 'addedName': cells[2] or None,
                        'removed': cells[3] or None, 'removedName': cells[4] or None, 'reason': cells[5]})
    members = []
    for row in doc.xpath('//table[@id="constituents"]//tr'):
        cells = [text(c) for c in row.xpath('./td')]
        if len(cells) >= 6:
            members.append({'symbol': cells[0], 'name': cells[1], 'added': cells[5] or None})
    return changes, members


RENAME = re.compile(r'changed its (?:ticker|name)|renamed', re.I)


def is_rename(c):
    """A ticker or name change (old symbol out, new symbol in): not an index change."""
    reason = c.get('reason') or ''
    if not (c.get('added') and c.get('removed') and RENAME.search(reason)):
        return False
    # The old symbol must be the one renamed ("ticker symbol from FLT to CPAY"), not a different
    # company whose slot the new name takes (2020: Ingersoll Rand replaced Cimarex, XEC).
    return 'ticker symbol' in reason or re.search(rf'\b{re.escape(c["removed"])}\b', reason) is not None


def build(changes, old_members, current):
    """Membership record: events per ticker since SINCE plus names removed after the revision."""
    cur = {m['symbol']: m for m in current}
    late_removed = [m for m in old_members if m['symbol'] not in cur]
    events = [{**c, 'rename': is_rename(c)} for c in changes if c['date'] >= SINCE.isoformat()]
    departed = {}
    for c in events:
        if c['removed'] and c['removed'] not in cur and not c['rename']:
            departed.setdefault(c['removed'], c['removedName'])
    for m in late_removed:
        departed.setdefault(m['symbol'], m['name'])
    return {
        'source': URL, 'revision': REVISION, 'revisionDate': '2026-08-10', 'retrieved': now_iso(),
        'license': 'Wikipedia, CC BY-SA 4.0',
        'changes': events,
        'lateRemoved': [{'symbol': m['symbol'], 'name': m['name'], 'added': m['added']} for m in late_removed],
        'departed': [{'symbol': s, 'yahoo': yahoo(s), 'name': n} for s, n in sorted(departed.items())],
        'note': 'Revizyondan sonra çıkarılan şirketlerin çıkış tarihi yayımlanmadığı için bugüne kadar üye sayılır.',
    }


def members_at(day, record, current):
    """Set of index symbols that were members on `day` (a date or ISO string)."""
    t = day.isoformat() if isinstance(day, date) else str(day)[:10]
    out = {m['symbol'] for m in current if (m.get('added') or '0000') <= t}
    cur = {m['symbol'] for m in current}
    # First event after t for each name that is not a current member.
    first = {}
    for c in sorted(record['changes'], key=lambda c: c['date']):
        if c['date'] <= t or c.get('rename'):     # a rename keeps the same company in the index
            continue
        for kind in ('added', 'removed'):
            s = c[kind]
            if s and s not in cur and s not in first:
                first[s] = kind
    out |= {s for s, kind in first.items() if kind == 'removed'}
    out |= {m['symbol'] for m in record['lateRemoved'] if (m.get('added') or '0000') <= t}
    return out


def download_departed(record):
    import pandas as pd
    import yfinance as yf
    tickers = [d['yahoo'] for d in record['departed']]
    frames, vols = [], []
    for i in range(0, len(tickers), 50):
        df = yf.download(tickers[i:i + 50], period='7y', interval='1d', auto_adjust=True, progress=False, threads=True, group_by='column')
        df = drop_unfinished(df)   # a run during the session gets no partial bar
        if not df.empty:
            one = not isinstance(df.columns, pd.MultiIndex)
            frames.append(df[['Close']].rename(columns={'Close': tickers[i]}) if one else df['Close'])
            vols.append(df[['Volume']].rename(columns={'Volume': tickers[i]}) if one else df['Volume'])
    close = pd.concat(frames, axis=1) if frames else pd.DataFrame()
    close = close.loc[:, close.notna().any()] if not close.empty else close
    CACHE.mkdir(parents=True, exist_ok=True)
    close.to_pickle(DEPARTED)
    if vols:   # traded value (USD) on the same days, for liquidity known at a past decision date
        (close * pd.concat(vols, axis=1).reindex(index=close.index, columns=close.columns)).astype('float32').to_pickle(DEPARTED_VOLUME)
    return sorted(close.columns)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--refresh', action='store_true', help='Re-read the Wikipedia revision')
    ap.add_argument('--prices', action='store_true', help='Download prices of names that left the index')
    ap.add_argument('--html', help='Parse a saved copy of the revision instead of fetching it')
    args = ap.parse_args()
    current = load('universe.json')['members']
    old = load('membership.json')
    if args.html or args.refresh or not old or old.get('revision') != REVISION:
        html = open(args.html, encoding='utf-8').read() if args.html else \
            urllib.request.urlopen(urllib.request.Request(URL, headers=UA), timeout=60).read().decode()
        changes, old_members = parse_revision(html)
        if len(changes) < 300 or len(old_members) < 480:
            raise SystemExit(f'Parsed {len(changes)} changes, {len(old_members)} members; refusing to overwrite.')
        record = build(changes, old_members, current)
    else:
        record = old
    if args.prices:
        download_departed(record)
        record['pricesRetrieved'] = now_iso()
    if DEPARTED.exists():
        import pandas as pd
        have = set(pd.read_pickle(DEPARTED).columns)
        for d in record['departed']:
            d['prices'] = d['yahoo'] in have
    record.update(contract.envelope('US', as_of=date.today(), sources=[URL, 'data/universe.json'],
                                    coverage={'changes': len(record['changes']), 'departed': len(record['departed']),
                                              'departedPriced': sum(1 for d in record['departed'] if d.get('prices')),
                                              'lateRemoved': len(record['lateRemoved'])},
                                    validation='partial' if record['lateRemoved'] else 'passed', methodology='membership@1',
                                    limitations=[record['note'], 'Wikipedia değişiklik tablosu seçilmiş değişiklikleri içerir; resmi S&P kaydı değildir.']))
    save('membership.json', record, indent=1)
    n = len(record['departed'])
    priced = sum(1 for d in record['departed'] if d.get('prices'))
    print(f"{len(record['changes'])} changes since {SINCE} · {n} departed names · {priced} with Yahoo prices · "
          f"{len(record['lateRemoved'])} removed after the revision")


if __name__ == '__main__':
    main()
