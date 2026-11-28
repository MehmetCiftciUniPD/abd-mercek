"""Insider trades (SEC Form 4) for the S&P 500 and the Nasdaq list.

Daily EDGAR form indexes list every Form 4 with the CIKs it is filed under;
filings whose issuer CIK belongs to a tracked company are downloaded and the
non-derivative table is parsed. Kept: open-market purchases (code P) and
sales (code S). Grants, option exercises, tax withholding and gifts are left
out because they say little about an insider's view. Sales flagged as made
under a Rule 10b5-1 trading plan (pre-scheduled) are marked.

Writes data/insiders.json: transactions of the last --keep days and, per
company, 90-day totals (buy and sell value, number of distinct buyers) and a
"cluster buy" flag (at least two insiders buying in 30 days).
Requires SEC_USER_AGENT (see sec.py); without it the previous file is kept.
"""
import argparse
import re
import xml.etree.ElementTree as ET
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
    out = []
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
        out.append({'d': txt(t, 'transactionDate'), 'code': code, 'shares': sh, 'price': px,
                    'value': clean(sh * px, 0) if px else None, 'after': after,
                    'chg': clean(sh / before, 4) if before else None})
    return {'issuerCik': (txt(issuer, 'issuerCik') or '').zfill(10) if issuer is not None else None,
            'symbol': txt(issuer, 'issuerTradingSymbol') if issuer is not None else None,
            'who': '; '.join(names)[:120], 'role': ', '.join(sorted(roles))[:120], 'plan': plan, 'tx': out}


def day_index(d):
    q = (d.month - 1) // 3 + 1
    t = get(f'https://www.sec.gov/Archives/edgar/daily-index/{d.year}/QTR{q}/form.{d:%Y%m%d}.idx')
    if not t:
        return []
    rows = []
    for line in t.splitlines():
        if not line.startswith('4 ') or line.startswith('4/A'):
            continue
        parts = re.split(r'\s{2,}', line.strip())
        if len(parts) >= 5 and parts[0] == '4':
            rows.append((parts[2].zfill(10), parts[4]))
    return rows


def summarise(txs):
    by = {}
    cut90 = (date.today() - timedelta(days=90)).isoformat()
    cut30 = (date.today() - timedelta(days=30)).isoformat()
    for t in txs:
        if (t['d'] or '') < cut90:
            continue
        b = by.setdefault(t['s'], {'buy': 0, 'sell': 0, 'buyers': set(), 'buyers30': set(), 'n': 0, 'last': ''})
        b['n'] += 1
        b['last'] = max(b['last'], t['d'] or '')
        if t['code'] == 'P':
            b['buy'] += t.get('value') or 0
            b['buyers'].add(t['who'])
            if (t['d'] or '') >= cut30:
                b['buyers30'].add(t['who'])
        elif not t.get('plan'):
            b['sell'] += t.get('value') or 0
    return {s: {'buy90': round(b['buy']), 'sell90': round(b['sell']), 'buyers90': len(b['buyers']), 'cluster': len(b['buyers30']) >= 2,
                'n90': b['n'], 'last': b['last']} for s, b in by.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=5, help='calendar days of indexes to scan')
    ap.add_argument('--keep', type=int, default=120)
    args = ap.parse_args()
    prev = load('insiders.json') or {'tx': [], 'seen': []}
    if not agent():
        print('SEC_USER_AGENT tanımlı değil; içeriden alımlar güncellenmedi.')
        return
    ciks = ticker_ciks()
    by_cik = {}
    for s, c in ciks.items():
        by_cik.setdefault(c, s)
    seen = prev.get('seen') or {}
    if isinstance(seen, list):  # older format
        seen = {a: date.today().isoformat() for a in seen}
    txs = list(prev.get('tx', []))
    todo, queued = [], set()
    for k in range(args.days, -1, -1):
        d = date.today() - timedelta(days=k)
        if d.weekday() >= 5:
            continue
        for cik, path in day_index(d):
            acc = path.rsplit('/', 1)[-1].replace('.txt', '')  # the same filing is listed under the issuer and each owner
            if cik in by_cik and acc not in seen and acc not in queued:
                todo.append((cik, path, acc, d.isoformat()))
                queued.add(acc)
    new = errors = 0
    for cik, path, acc, day in todo:
        try:
            doc = get('https://www.sec.gov/Archives/' + path)
            f = parse_form4(doc) if doc else None
        except Exception as e:
            errors += 1  # not marked as seen: retried on the next run
            print('form 4', path, str(e)[:100])
            continue
        seen[acc] = day
        if not f or f['issuerCik'] not in by_cik:
            continue
        sym = by_cik[f['issuerCik']]
        url = f"https://www.sec.gov/Archives/edgar/data/{int(f['issuerCik'])}/{acc.replace('-', '')}/{acc}-index.htm"
        for i, t in enumerate(f['tx']):
            txs.append({'s': sym, 'who': f['who'], 'role': f['role'], 'plan': f['plan'], 'url': url, 'acc': acc, 'i': i, **t})
            new += 1
    cut = (date.today() - timedelta(days=args.keep)).isoformat()
    uniq = {}
    for t in txs:  # one row per (filing, transaction)
        uniq[(t.get('acc'), t.get('i'), t['s'], t.get('d'), t.get('shares'))] = t
    txs = [t for t in uniq.values() if (t.get('d') or '') >= cut]
    seen = {a: d for a, d in seen.items() if d >= cut}
    txs.sort(key=lambda t: (t.get('d') or '', t['s']), reverse=True)
    save('insiders.json', {'generated': now_iso(), 'source': 'SEC EDGAR Form 4 (günlük dizinler)', 'keepDays': args.keep,
                           'tx': txs, 'companies': summarise(txs), 'seen': seen})
    print(f'{len(todo)} filings checked, {new} new open-market trades, {errors} errors, {len(txs)} kept')


if __name__ == '__main__':
    main()
