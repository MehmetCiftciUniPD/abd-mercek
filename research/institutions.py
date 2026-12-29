"""What well-known funds bought and sold last quarter (SEC 13F-HR filings).

For each fund in FUNDS, the two latest 13F-HR reports are compared position by
position (by CUSIP): new positions, additions, reductions and full exits.
13F reports are filed up to 45 days after quarter end and list US long equity
positions only (no shorts, no cash, no foreign shares), so they are a late,
partial picture of a portfolio.

Holdings are matched to tickers by CUSIP, with SEC's fails-to-deliver files as the list of CUSIPs and tickers, else by
the full company name; unmatched ones are kept with their name only. Each CIK is checked against the expected fund name
and skipped on a mismatch. A fund whose last own report is more than a quarter older than the others' is left out.

Writes data/institutions.json. Requires SEC_USER_AGENT (see sec.py).
"""
import io
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from urllib.parse import urljoin

from common import clean, load, now_iso, save
from sec import agent, get, get_json

FUNDS = [  # (label, CIK, word that must appear in the SEC entity name)
    ('Berkshire Hathaway (Warren Buffett)', '0001067983', 'BERKSHIRE'),
    ('Pershing Square (Bill Ackman)', '0001336528', 'PERSHING'),
    ('Scion (Michael Burry)', '0001649339', 'SCION'),
    ('Bridgewater Associates', '0001350694', 'BRIDGEWATER'),
    ('Renaissance Technologies', '0001037389', 'RENAISSANCE'),
    ('Appaloosa (David Tepper)', '0001656456', 'APPALOOSA'),
    ('Duquesne Family Office (Stanley Druckenmiller)', '0001536411', 'DUQUESNE'),
    ('Baupost Group (Seth Klarman)', '0001061768', 'BAUPOST'),
    ('Third Point (Dan Loeb)', '0001040273', 'THIRD POINT'),
    ('Tiger Global', '0001167483', 'TIGER'),
    ('Coatue Management', '0001135730', 'COATUE'),
    ('Lone Pine Capital', '0001061165', 'LONE PINE'),
    ('Viking Global', '0001103804', 'VIKING'),
    ('Soros Fund Management', '0001029160', 'SOROS'),
    ('ARK Investment (Cathie Wood)', '0001697748', 'ARK'),
    ('Citadel Advisors', '0001423053', 'CITADEL'),
]
STOP = re.compile(r'\b(INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|LTD|LIMITED|PLC|HOLDINGS?|GROUP|N ?V|S ?A|AG|SE|THE|CL(ASS)? ?[A-C]|COM|NEW|DEL|ORD|SHS|ADR|SPONSORED|LLC|LP|TR(UST)?)\b')


def norm(name):
    n = re.sub(r'[^A-Z0-9 ]', ' ', (name or '').upper().replace("'", '').replace('\u2019', ''))
    return re.sub(r'\s+', ' ', STOP.sub(' ', n)).strip()


FAILS = ('https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data', 'https://www.sec.gov/data/foiadocsfailsdatahtm',
         'https://www.sec.gov/foia/docs/failsdata.htm')   # the page has moved; the first with links is used


def cusip_symbols(n=6):
    """{CUSIP: ticker} from SEC's fails-to-deliver files, the free official list that holds both (newest file wins)."""
    links = {}
    for page in FAILS:
        links = {m[2]: urljoin(page, m[1]) for m in re.finditer(r'href="([^"]*?cnsfails(\d{6}[ab])[^"/]*\.zip)"', get(page, missing=(403, 404)) or '')}
        if links:
            break
    out = {}
    for key in sorted(links)[-n:]:
        try:
            with zipfile.ZipFile(io.BytesIO(get(links[key], binary=True))) as z:
                text = z.read(z.namelist()[0]).decode('latin-1')
        except Exception as e:   # the other files still hold nearly every CUSIP
            print('CUSIP dosyası okunamadı:', key, f'{type(e).__name__} {str(e)[:100]}')
            continue
        for line in text.splitlines()[1:]:
            f = line.split('|')      # SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE
            if len(f) >= 4 and len(f[1].strip()) == 9 and f[2].strip():
                out[f[1].strip().upper()] = f[2].strip().upper()
    return out


class Matcher:
    """The tracked ticker of a 13F position: by CUSIP, else by the full company name when only one company has it.
    Shorter name matches are not used: "APPLE HOSPITALITY REIT" would be Apple, "TARGET HOSPITALITY" Target."""
    def __init__(self, cusips):
        members = [m for u in ('sp500', 'nasdaq') for m in (load('universe.json', universe=u) or {}).get('members', [])]
        self.cusips, names = cusips, {}
        self.symbols = {re.sub(r'[^A-Z0-9]', '', m['symbol'].upper()): m['symbol'] for m in members}   # BRK.B is BRKB there
        for m in members:
            names.setdefault(norm(m['name']), set()).add(m['symbol'])
        self.names = {n: next(iter(s)) for n, s in names.items() if n and len(s) == 1}

    def get(self, cusip, name):
        known = self.cusips.get((cusip or '').strip().upper())
        if known:
            return self.symbols.get(re.sub(r'[^A-Z0-9]', '', known))
        return self.names.get(norm(name))


def split_between(splits, start, end):
    """New shares per old one from the splits after `start` up to `end`."""
    return math.prod(r for d, r in splits or [] if start < d <= end and r and r > 0)


def compare(cur, old, tot, tot_old, factor=lambda key: 1):
    """Position changes between two reports ({key: position}). Splits of the quarter are not purchases (APH, CRWD and
    MNST in 2026 Q3): the older count is put on the new basis. A company without a known ticker has no split record;
    when its count moved as much as its price moved the other way, nothing is said about it."""
    changes = []
    for key in set(cur) | set(old):
        a, b = cur.get(key), old.get(key)
        sa, sb = (a or {}).get('shares', 0), (b or {}).get('shares', 0) * factor(key)
        kind = 'yeni' if not b else 'çıkış' if not a else 'artırdı' if sa > sb * 1.05 else 'azalttı' if sa < sb * 0.95 else None
        if not kind:
            continue
        if a and b and not a.get('s') and sa and sb and a['value'] and b['value'] and not 0.7 < sa / sb < 1.4:
            if abs(math.log((sa / sb) * (a['value'] / sa) / (b['value'] / sb))) < 0.15:
                continue
        changes.append({'name': (a or b)['name'], 's': (a or b).get('s'), 'kind': kind, 'chg': clean(sa / sb - 1, 3) if sa and sb else None,
                        'weight': clean((a or {}).get('value', 0) / tot, 4), 'prevWeight': clean((b or {}).get('value', 0) / tot_old, 4)})
    return changes


def by_company(found, matcher):
    """Positions by ticker (a new CUSIP after a reorganisation is not a sale and a purchase), else by CUSIP."""
    out = {}
    for cusip, p in found.items():
        s = matcher.get(cusip, p['name'])
        rec = out.setdefault(s or cusip, {'name': p['name'], 's': s, 'value': 0, 'shares': 0})
        rec['value'] += p['value']
        rec['shares'] += p['shares']
    return out


def quarters(recent):
    """[(period, accession, filed)] of the 13F-HR reports, one per quarter (the last filed), newest first."""
    latest = {}
    for form, period, acc, filed in zip(recent['form'], recent['reportDate'], recent['accessionNumber'], recent['filingDate']):
        if form == '13F-HR' and (period not in latest or filed > latest[period][2]):
            latest[period] = (period, acc, filed)
    return sorted(latest.values(), reverse=True)


def days_apart(a, b):
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def holdings(cik, acc):
    base = f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace("-", "")}'
    files = (get_json(base + '/index.json') or {}).get('directory', {}).get('item', [])
    xmls = [f['name'] for f in files if f['name'].lower().endswith('.xml') and 'primary_doc' not in f['name'].lower()]
    if not xmls:
        return None
    root = ET.fromstring(get(base + '/' + xmls[0], binary=True))
    out = {}
    for it in root.iter():
        if not it.tag.endswith('infoTable'):
            continue
        g = lambda tag: next((x.text for x in it.iter() if x.tag.endswith(tag)), None)
        if g('putCall') or (g('sshPrnamtType') or 'SH').strip().upper() != 'SH':
            continue  # options and bond principal are not shares owned
        cusip = g('cusip')
        val, sh = clean(g('value')), clean(g('sshPrnamt'))
        if not cusip or val is None:
            continue
        rec = out.setdefault(cusip, {'name': g('nameOfIssuer'), 'value': 0, 'shares': 0})
        rec['value'] += val
        rec['shares'] += sh or 0
    return out


def main():
    prev = load('institutions.json')
    if not agent():
        print('SEC_USER_AGENT tanımlı değil; 13F verisi güncellenmedi.')
        return
    try:
        cusips = cusip_symbols()
    except Exception as e:
        cusips = {}
        print('CUSIP listesi okunamadı; yalnızca tam ad eşleşmesi kullanılıyor:', f'{type(e).__name__} {str(e)[:100]}')
    print(f'{len(cusips)} CUSIP')
    if not cusips and (prev or {}).get('cusips'):
        print('CUSIP listesi yok; önceki dosya kalıyor.')
        return
    matcher = Matcher(cusips)
    splits = {s: f.get('splits') for u in ('sp500', 'nasdaq') for s, f in ((load('fundamentals.json', universe=u) or {}).get('companies') or {}).items()}
    reports, left = [], []
    for label, cik, word in FUNDS:
        try:
            sub = get_json(f'https://data.sec.gov/submissions/CIK{cik}.json')
            if not sub or word not in (sub.get('name') or '').upper():
                print('atlandı (ad uyuşmadı ya da yok):', label, sub and sub.get('name'))
                continue
            q = quarters(sub['filings']['recent'])
        except Exception as e:
            print(label, 'okunamadı:', f'{type(e).__name__} {str(e)[:120]}')
            continue
        if len(q) >= 2:
            reports.append((label, cik, q))
    newest = max((q[0][0] for *_, q in reports), default=None)
    funds, flows = [], {}
    for label, cik, q in reports:
        (period, acc, filed), (before, acc_old, _) = q[:2]
        if days_apart(period, newest) > 100:
            # No report of its own any more (Scion since 2025-09-30, Pershing Square since 2026-03-31): not today's portfolio.
            left.append({'label': label, 'period': period})
            print(f'{label}: son raporu {period}; güncel değil, listelenmiyor')
            continue
        try:
            cur, old = holdings(cik, acc), holdings(cik, acc_old)
        except Exception as e:
            print(label, 'okunamadı:', f'{type(e).__name__} {str(e)[:120]}')
            continue
        if not cur or old is None:
            continue
        cur, old = by_company(cur, matcher), by_company(old, matcher)
        # Values switched from thousands to dollars in 2023 filings; compare shares, report value as the share of the portfolio.
        tot, tot_old = sum(x['value'] for x in cur.values()) or 1, sum(x['value'] for x in old.values()) or 1
        follows = days_apart(period, before) <= 100   # else a quarter is missing between the two
        changes = compare(cur, old, tot, tot_old, lambda key: split_between(splits.get(key), before, period)) if follows else []
        for c in changes:
            if c['s']:
                fl = flows.setdefault(c['s'], {'buy': [], 'sell': []})
                (fl['buy'] if c['kind'] in ('yeni', 'artırdı') else fl['sell']).append(label.split(' (')[0])
        top = sorted(cur.values(), key=lambda x: -x['value'])[:10]
        funds.append({'label': label, 'cik': cik, 'period': period, 'prevPeriod': before if follows else None, 'filed': filed, 'positions': len(cur),
                      'url': f'https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=13F-HR',
                      'top': [{'name': x['name'], 's': x['s'], 'weight': clean(x['value'] / tot, 4)} for x in top],
                      'changes': sorted(changes, key=lambda c: -max(c['weight'] or 0, c['prevWeight'] or 0))[:40]})
        print(f"{label}: {period} vs {before}, {len(cur)} pozisyon, {sum(bool(x['s']) for x in cur.values())} eşleşti, {len(changes)} değişiklik")
    if not funds or len(funds) < 0.6 * len((prev or {}).get('funds', [])):
        print(f'{len(funds)} fon okunabildi; dosya yazılmadı.')
        return
    save('institutions.json', {'generated': now_iso(), 'source': 'SEC EDGAR 13F-HR', 'cusips': len(cusips), 'funds': funds, 'notCurrent': left,
                               'flows': {s: {'buy': sorted(set(v['buy'])), 'sell': sorted(set(v['sell']))} for s, v in flows.items()}})


if __name__ == '__main__':
    main()
