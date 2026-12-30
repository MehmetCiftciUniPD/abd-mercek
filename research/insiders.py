"""Insider trades (SEC Form 4) for the S&P 500 and the Nasdaq list.

Daily EDGAR form indexes list every Form 4 with the CIKs it is filed under;
filings whose issuer CIK belongs to a tracked company are downloaded and the
non-derivative table is parsed. Kept: purchases (code P) and sales (code S) for
money; the codes cover open-market and private trades alike (SEC: "open market or private
purchase"). A purchase
whose footnote says it was made in an offering or a private sale is marked `off` (true or false; absent until the footnotes
have been read) and stays out of the buy totals: the price was set by the deal, not found cheap on the exchange. Grants, option exercises, tax withholding and gifts are left
out because they say little about an insider's view. Sales flagged as made
under a Rule 10b5-1 trading plan (pre-scheduled) are marked.

Writes data/insiders.json: transactions of the last --keep days and, per
company, 90-day totals (buy and sell value, number of distinct buyers) and a
"cluster buy" flag (at least two directors or officers buying in 30 days).
`days` lists the filing days read in full and `from` the start of the unbroken stretch up to today: until 90 days are
covered the page names that date instead of "90 days", and null means the newest days could not be read. Amended filings (4/A) are not read.
Requires SEC_USER_AGENT (see sec.py); without it the previous file is kept.
"""
import argparse
import json
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from common import clean, load, now_iso, save
from sec import agent, get, ticker_ciks

ROLE = [('isDirector', 'Yönetim kurulu üyesi'), ('isOfficer', 'Yönetici'), ('isTenPercentOwner', '%10+ ortak')]


def txt(el, path):
    x = el.find(path)
    if x is None:
        return None
    v = x.find('value')
    return (v.text if v is not None else x.text or '').strip() or None


OFFERING = re.compile(r'public offering|underwritten|private placement|(securities|stock|share) purchase agreement|subscription agreement'
                      r'|directed share program|registered direct|rights offering|follow-on|privately[- ]negotiated|private (transaction|purchase|sale)'
                      r'|in (the|an) (\S+ ){0,3}offering|offering of|from the (issuer|company)\b|\bIPO\b|\bPIPE\b', re.I)
BOUGHT = re.compile(r'purchas|acquir|bought|issued', re.I)
# The offering is only mentioned: a trade on the market after it, a price compared with it, a lock-up, an earlier sale.
MENTIONED = re.compile(r'open[- ]market|in the market|multiple transactions|(following|after|since|below|above|prior to|before) the\b[^,;]{0,60}offering'
                       r'|lock-?up|matchable|not to sell', re.I)
HOLDING = re.compile(r'includ|previously|following (this|the reported)', re.I)   # a note on what the owner holds, not on this trade
SENTENCE = re.compile(r'(?<=[.;])(?<!Inc\.)(?<!Corp\.)(?<!Ltd\.)(?<!Co\.)(?<!No\.)(?<!L\.P\.)(?<!U\.S\.)\s+(?=[A-Z"])')


def in_offering(row, notes):
    """Whether a footnote of this row says the shares were bought in an offering or privately: the phrase and the purchase
    stand in one sentence, and the sentence does not only mention an offering."""
    held = {id(r) for part in ('ownershipNature', 'postTransactionAmounts') for el in row.iter(part) for r in el.iter('footnoteId')}
    for ref in row.iter('footnoteId'):
        for sentence in SENTENCE.split(notes.get(ref.get('id')) or ''):
            if OFFERING.search(sentence) and BOUGHT.search(sentence) and not MENTIONED.search(sentence) \
                    and not (id(ref) in held and HOLDING.search(sentence)):
                return True
    price = [notes.get(r.get('id')) or '' for r in row.iterfind('transactionAmounts/transactionPricePerShare/footnoteId')]
    return any(re.search(r'\b(at|is|was|equals?|represents|reflects|equal to) (the |an? )?(\S+ ){0,4}public offering price', n, re.I) and not MENTIONED.search(n)
               and not re.search(r'lower|exceed|discount|for reference|first day of trading', n, re.I) for n in price)


def ipo_days(root, notes):
    """Days on which this filing's preferred shares were converted (code C) at the closing of the initial public offering. A
    purchase of the same day in the same filing, at one price, is the owner's part of the offering; it often has no
    footnote of its own (LYCA, WWB and CTY, 2026-10 and -11)."""
    days = set()
    for t in list(root.iter('nonDerivativeTransaction')) + list(root.iter('derivativeTransaction')):
        said = ' '.join(notes.get(r.get('id')) or '' for r in t.iter('footnoteId'))
        if txt(t, 'transactionCoding/transactionCode') == 'C' and re.search(r'(closing|completion|consummation|in connection with)\b[^;]{0,90}(initial public offering|\bIPO\b)', said, re.I):
            days.add(txt(t, 'transactionDate'))
    return days


def one_price(row, notes):
    """An offering has one round price (whole or half dollars); a market purchase has none, or a note on its average."""
    px = clean(txt(row, 'transactionAmounts/transactionPricePerShare'))
    return bool(px) and px * 2 % 1 == 0 and not any(re.search(r'average|multiple transactions|prices? ranging|open[- ]market', notes.get(r.get('id')) or '', re.I) for r in row.iter('footnoteId'))


# "Common Stock (and associated Preferred Stock Purchase Rights)" is common stock; an ADS is the share, a plain depositary share a preferred one.
NOTES = 2   # version of the footnote rules; a purchase left unmarked by an older one is read again
NOT_SHARES = re.compile(r'^(?!.*\b(common|ordinary)\b)(depositary|.*(preferred|preference|\bpfd\b|\bpref\b|warrant|\bnotes?\b|debenture|\bbonds?\b))', re.I)


def parse_form4(doc):
    m = re.search(r'<XML>(.*?)</XML>', doc, re.S | re.I)
    if not m:
        return None
    xml = m.group(1).strip()
    root = ET.fromstring(xml.encode() if xml.startswith('<?xml') else xml)
    issuer = root.find('issuer')
    owners = root.findall('reportingOwner')
    names, roles = [], set()
    for o in owners:
        n = txt(o, 'reportingOwnerId/rptOwnerName')
        if n:
            names.append(n)
        rel = o.find('reportingOwnerRelationship')
        if rel is not None:
            for tag, label in ROLE:
                if (txt(rel, tag) or '').lower() in ('1', 'true'):
                    roles.add(label)
            title = txt(rel, 'officerTitle')
            if title:
                roles.add(title)
    flag = txt(root, 'aff10b5One')
    if flag is not None:  # explicit checkbox on filings since 2023
        plan = flag.lower() in ('1', 'true')
    else:
        footnotes = ' '.join((f.text or '') for f in root.iter('footnote')).lower()
        plan = bool(re.search(r'pursuant to (a |the )?(rule )?10b5-1', footnotes)) and 'not pursuant' not in footnotes
    notes = {f.get('id'): ' '.join(''.join(f.itertext()).split()) for f in root.iter('footnote')}
    out, ipo = [], ipo_days(root, notes)
    for t in root.iter('nonDerivativeTransaction'):
        code = txt(t, 'transactionCoding/transactionCode')
        if code not in ('P', 'S'):
            continue
        sh = clean(txt(t, 'transactionAmounts/transactionShares'))
        px = clean(txt(t, 'transactionAmounts/transactionPricePerShare'))
        after = clean(txt(t, 'postTransactionAmounts/sharesOwnedFollowingTransaction'))
        if not sh:
            continue
        before = (after - sh if code == 'P' else after + sh) if after is not None else None
        out.append({'d': txt(t, 'transactionDate'), 'code': code, 'title': (txt(t, 'securityTitle') or '')[:80], 'shares': sh, 'price': px,
                    'value': clean(sh * px, 0) if px else None, 'after': after,
                    'chg': clean(sh / before, 4) if before else None, **({'off': in_offering(t, notes) or (txt(t, 'transactionDate') in ipo and one_price(t, notes))} if code == 'P' else {})})
    return {'issuerCik': (txt(issuer, 'issuerCik') or '').zfill(10) if issuer is not None else None,
            'symbol': txt(issuer, 'issuerTradingSymbol') if issuer is not None else None,
            'who': '; '.join(names)[:120], 'role': ', '.join(sorted(roles))[:120], 'plan': plan, 'tx': out}


LATE = 'süre doldu'
INDEX = 'https://www.sec.gov/Archives/edgar/daily-index'
LINE = re.compile(r'^4\s+\S.*?\s(\d{1,10})\s+[\d-]{8,10}\s+(edgar/\S+\.txt)\s*$')


def index_files(d, _seen={}):
    """Names of the daily index files of the quarter of d (index.json of the directory). Empty when SEC refuses or lacks
    the directory: a quarter that has just begun, or a client SEC does not accept (main tells the two apart)."""
    q = f'{d.year}/QTR{(d.month - 1) // 3 + 1}'
    if q not in _seen:
        text = get(f'{INDEX}/{q}/index.json', missing=(403, 404))
        js = json.loads(text) if text else None
        _seen[q] = {x['name'] for x in ((js or {}).get('directory') or {}).get('item', [])}
    return _seen[q]


def day_index(d):
    """[(CIK, path)] of the day's Form 4 filings; None when SEC has no index for the day (a holiday, or not built yet).
    The directory's own list decides: SEC answers a missing file with 403, the code of a refused client."""
    name = f'form.{d:%Y%m%d}.idx'
    if name not in index_files(d):
        return None
    t = get(f'{INDEX}/{d.year}/QTR{(d.month - 1) // 3 + 1}/{name}')
    return None if t is None else [(m[1].zfill(10), m[2]) for m in map(LINE.match, t.splitlines()) if m]


def same_trade_once(txs):
    """A fund, its managers and the family companies behind a holding report one trade in separate filings: same day, price,
    amount and holding after it. Counted once when one of them is a 10% owner or has no post in the company (QVT Financial
    and its two directors at ROIV, 2026-12: three times 190 million $). Managers' trades stay apart, however alike."""
    key = lambda t: (t['s'], t.get('d'), t['code'], t.get('shares'), t.get('price'), t.get('after'))
    holders = {key(t) for t in txs if t.get('after') is not None and (not t.get('role') or '%10+' in t['role'])}
    out, first = [], {}
    for t in txs:
        if key(t) in holders and first.setdefault(key(t), t.get('acc')) != t.get('acc'):
            continue
        out.append(t)
    return out


def weekly_closes():
    """{symbol: ([dates], [closes])} of both universes, from the stored weekly history."""
    out = {}
    for u in ('sp500', 'nasdaq'):
        for s, h in ((load('price-history.json', universe=u) or {}).get('companies') or {}).items():
            out[s] = (h.get('d') or [], h.get('c') or [])
    return out


def gap(t, closes):
    """The price of a trade over the share's weekly close; None without either."""
    days, prices = closes.get(t['s'], ([], []))
    if not t.get('price') or not t.get('d'):
        return None
    near = min(((abs((date.fromisoformat(d) - date.fromisoformat(t['d'])).days), c) for d, c in zip(days[-40:], prices[-40:]) if c), default=None)
    return t['price'] / near[1] if near and near[0] <= 10 else None


def fits(t, closes):
    r = gap(t, closes)
    return None if r is None else 0.75 <= r <= 4 / 3


def stored_splits():
    return {s: c.get('splits') or [] for u in ('sp500', 'nasdaq')
            for s, c in ((load('fundamentals.json', universe=u) or {}).get('companies') or {}).items()}


def name_other_papers(txs, closes, splits):
    """The amounts are right whatever paper changed hands, the price is not the share's: ordinary shares under an ADS (LI),
    another class (DGICB's owner buys class A), shares before a split (TRLN 1:35, SNDK 8:1). Such rows keep the filing's
    title and `split` where one followed; the title of a trade that fits is not stored. Preferred shares, warrants and
    notes (FCNCA at 17 $ beside 2,073) are `other` and left out of the totals."""
    for t in txs:
        if NOT_SHARES.search(t.get('title') or ''):
            t['other'] = True
            continue
        near = fits(t, closes)
        t.pop('split', None)
        later = [r for d, r in splits.get(t['s'], []) if (t.get('d') or '9') < d]
        if near is False and later and 0.6 <= gap(t, closes) / later[-1] <= 1.67:
            t['split'] = later[-1]
        if near is not False:
            t.pop('title', None)


def drop_totals_as_price(txs, closes):
    """Some filers write the trade's total into the price-per-share field (SBLK 2026-12-21: 2,000 shares "at 56,340 $", a share
    was 28 $; it stood as a sale of 113 million). Where the "price" is at least three times the week's close and, divided by
    the shares, comes within 15% of it, price and amount are emptied; `priceFiled` keeps what was filed. Gives the number."""
    n = 0
    for t in txs:
        days, prices = closes.get(t['s'], ([], []))
        if not t.get('price') or not t.get('shares') or not t.get('d') or t['shares'] < 2:
            continue
        near = min(((abs((date.fromisoformat(d) - date.fromisoformat(t['d'])).days), c) for d, c in zip(days[-40:], prices[-40:]) if c), default=None)
        if near and near[0] <= 14 and t['price'] >= 3 * near[1] and abs(t['price'] / t['shares'] / near[1] - 1) <= 0.15:
            t.update(priceFiled=t['price'], price=None, value=None)
            n += 1
    return n


def summarise(txs):
    by = {}
    cut90 = (date.today() - timedelta(days=90)).isoformat()
    cut30 = (date.today() - timedelta(days=30)).isoformat()
    for t in txs:
        if (t['d'] or '') < cut90 or t.get('other'):
            continue
        b = by.setdefault(t['s'], {'buy': 0, 'offer': 0, 'sell': 0, 'buyers': set(), 'buyers30': set(), 'n': 0, 'last': ''})
        b['n'] += 1
        b['last'] = max(b['last'], t['d'] or '')
        if t['code'] == 'P' and t.get('off'):
            b['offer'] += t.get('value') or 0
        elif t['code'] == 'P':
            b['buy'] += t.get('value') or 0
            b['buyers'].add(t['who'])
            # A cluster is managers buying together; funds that only hold more than 10% are not counted as managers.
            if (t['d'] or '') >= cut30 and (t.get('role') or '') not in ('', '%10+ ortak'):
                b['buyers30'].add(t['who'])
        elif not t.get('plan'):
            b['sell'] += t.get('value') or 0
    return {s: {'buy90': round(b['buy']), 'sell90': round(b['sell']), 'buyers90': len(b['buyers']), 'cluster': len(b['buyers30']) >= 2,
                'n90': b['n'], 'last': b['last'], **({'offer90': round(b['offer'])} if b['offer'] else {})} for s, b in by.items()}


def covered_from(done, today, window):
    """The first day from which every weekday up to today has been read; None when the newest one has not."""
    start = None
    for k in range(window + 1):
        d = today - timedelta(days=k)
        if d.weekday() >= 5:
            continue
        if d.isoformat() not in done:
            break
        start = d.isoformat()
    return start


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--window', type=int, default=95, help='days that must be read: the 90-day totals and two days to file')
    ap.add_argument('--minutes', type=float, default=25, help='stop after this long; the next run reads the older days')
    ap.add_argument('--keep', type=int, default=120)
    args = ap.parse_args()
    prev = load('insiders.json') or {}
    if not agent():
        print('SEC_USER_AGENT tanımlı değil; içeriden alımlar güncellenmedi.')
        return
    ciks, today, start = ticker_ciks(), date.today(), time.monotonic()
    by_cik, alias = {}, {}
    for s, c in ciks.items():
        if by_cik.setdefault(c, s) != s:
            alias[s] = by_cik[c]   # another share class: one Form 4 for the company
    seen = dict(prev['seen']) if isinstance(prev.get('seen'), dict) else {}
    txs, done = list(prev.get('tx', [])), set(prev.get('days', []))
    tries = dict(prev.get('tries') or {})   # {filing: runs in which it could not be read}
    prev_acc = {t.get('acc') for t in txs}
    known = set(done)   # and the newest days that are complete as far as SEC has them now
    unlisted, accepted, bad_days = set(), False, 0
    late = lambda: time.monotonic() - start > args.minutes * 60
    checked = new = errors = 0

    def read(item):
        cik, path, acc = item
        if late():
            return item, None, LATE
        try:
            doc = get('https://www.sec.gov/Archives/' + path)
            return item, parse_form4(doc) if doc else None, None
        except Exception as e:   # one filing that cannot be read never stops the others
            return item, None, f'{type(e).__name__} {str(e)[:100]}'
    # Newest day first, so an unfinished first run still covers the latest weeks without a gap.
    for k in range(args.window + 1):
        d = today - timedelta(days=k)
        if d.weekday() >= 5 or d.isoformat() in done:
            continue
        if late():
            print(f'{args.minutes:g} dakikalık süre doldu; daha eski günler sonraki çalışmada okunur.')
            break
        try:
            rows = day_index(d)
            listed = bool(index_files(d))
        except Exception as e:
            print('dizin okunamadı:', d, f'{type(e).__name__} {str(e)[:100]}')
            bad_days += 1
            if bad_days == 3:   # SEC does not answer; what has been read so far is kept
                break
            continue
        if not listed:
            unlisted.add(d.isoformat())
            if k > 5:
                print('SEC dizin listesini vermedi:', d)
                break
            continue
        accepted = True
        if rows is None:
            known.add(d.isoformat())
            if k > 5:
                done.add(d.isoformat())   # a holiday
            continue
        todo = {}   # the same filing is listed under the issuer and each owner
        for cik, path in rows:
            acc = path.rsplit('/', 1)[-1].replace('.txt', '')
            if cik in by_cik and acc not in seen:
                todo.setdefault(acc, (cik, path, acc))
        failed = 0
        with ThreadPoolExecutor(max_workers=6) as pool:   # sec.get spaces the requests of all threads
            for (cik, path, acc), f, error in pool.map(read, todo.values()):
                checked += 1
                if error:
                    failed += 1
                    if error is LATE:
                        continue
                    tries[acc] = tries.get(acc, 0) + 1
                    print('form 4', path, error)
                    if tries[acc] >= 4:   # given up: one broken filing must not keep its day open for good
                        seen[acc] = d.isoformat()
                    continue
                seen[acc] = d.isoformat()
                if not f or f['issuerCik'] not in by_cik:
                    continue
                url = f"https://www.sec.gov/Archives/edgar/data/{int(f['issuerCik'])}/{acc.replace('-', '')}/{acc}-index.htm"
                for i, t in enumerate(f['tx']):
                    txs.append({'s': by_cik[f['issuerCik']], 'who': f['who'], 'role': f['role'], 'plan': f['plan'], 'url': url, 'acc': acc, 'i': i, **t})
                    new += 1
        errors += failed
        if failed <= 2:   # a filing or two that is tried again next time does not make the day a gap
            known.add(d.isoformat())
        if not failed and k >= 2:   # the last two days are looked at again: their index can still grow
            done.add(d.isoformat())
    # Rows stored before 2026-12-30 lack the footnotes of purchases and the paper's name: where one is needed the filing is read once more.
    old, closes = {}, weekly_closes()
    if prev.get('notes', 1) < NOTES:
        for t in txs:
            if t.get('off') is False and t.get('acc') in prev_acc:
                del t['off']
    for t in txs:
        if t.get('url') and ((t['code'] == 'P' and 'off' not in t) or ('title' not in t and fits(t, closes) is False)):
            old.setdefault(t['acc'], []).append(t)
    if old and accepted:
        failed_notes = 0
        path = lambda t: re.search(r'edgar/data/\d+/', t['url'])[0] + t['acc'] + '.txt'
        with ThreadPoolExecutor(max_workers=6) as pool:
            for (_, _, acc), f, error in pool.map(read, [(None, path(r[0]), acc) for acc, r in old.items()]):
                failed_notes += bool(error) or not f
                for t in old[acc] if f and not error else []:
                    if t['i'] < len(f['tx']) and f['tx'][t['i']]['shares'] == t['shares']:
                        t.update({k: v for k, v in f['tx'][t['i']].items() if k in ('off', 'title')})
        print(f"{len(old) - failed_notes} eski bildirimin dipnotu ve kıymet adı okundu, {failed_notes} okunamadı; {sum('title' not in t or (t['code'] == 'P' and 'off' not in t) for r in old.values() for t in r)} satır sonraki çalışmaya kaldı.")
    if accepted:
        known |= unlisted   # the directory of a quarter that has just begun: nothing to read there yet
    cut = (today - timedelta(days=args.keep)).isoformat()
    uniq = {(t.get('acc'), t.get('i')): t for t in txs}
    txs = [t for t in uniq.values() if (t.get('d') or '') >= cut]
    txs.sort(key=lambda t: (t.get('d') or '', t['s']), reverse=True)
    txs = same_trade_once(txs)
    odd = drop_totals_as_price(txs, closes)
    name_other_papers(txs, closes, stored_splits())
    if odd:
        print(f'{odd} bildirimde hisse fiyatı yerine toplam tutar yazılmış; fiyat ve tutar boş bırakıldı.')
    seen = {a: d for a, d in seen.items() if d >= cut}
    done = {d for d in done if d >= cut}
    if not accepted or not seen:
        print('SEC dizinleri okunamadı; dosya yazılmadı, önceki dosya kalıyor.')
        return
    save('insiders.json', {'generated': now_iso(), 'source': 'SEC EDGAR Form 4 (günlük dizinler)', 'keepDays': args.keep, 'notes': NOTES,
                           'from': covered_from(known, today, args.window),
                           'tx': txs, 'companies': summarise(txs), 'alias': alias, 'days': sorted(done),
                           'tries': {a: n for a, n in tries.items() if a not in seen}, 'seen': seen})
    print(f'{checked} filings checked, {new} new trades, {errors} errors, {len(txs)} kept')


if __name__ == '__main__':
    main()
