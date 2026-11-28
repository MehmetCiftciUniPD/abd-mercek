"""What well-known funds bought and sold last quarter (SEC 13F-HR filings).

For each fund in FUNDS, the two latest 13F-HR reports are compared position by
position (by CUSIP): new positions, additions, reductions and full exits.
13F reports are filed up to 45 days after quarter end and list US long equity
positions only (no shorts, no cash, no foreign shares), so they are a late,
partial picture of a portfolio.

Holdings are matched to tickers by issuer name against the S&P 500 and the
Nasdaq list (13F reports carry CUSIPs, which have no free ticker mapping);
unmatched names are kept with their name only. Each CIK is checked against
the expected fund name and skipped on a mismatch.

Writes data/institutions.json. Requires SEC_USER_AGENT (see sec.py).
"""
import re
import xml.etree.ElementTree as ET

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


class NameIndex:
    """Issuer name -> ticker: exact normalised name, then the first two words, then a unique first word."""
    def __init__(self):
        self.full, self.two, self.one = {}, {}, {}
        for u in ('sp500', 'nasdaq'):
            for m in (load('universe.json', universe=u) or {}).get('members', []):
                n = norm(m['name'])
                w = n.split()
                self.full.setdefault(n, m['symbol'])
                if len(w) >= 2:
                    self.two.setdefault(' '.join(w[:2]), m['symbol'])
                if w:
                    self.one.setdefault(w[0], []).append(m['symbol'])

    def get(self, name):
        n = norm(name)
        w = n.split()
        if n in self.full:
            return self.full[n]
        if len(w) >= 2 and ' '.join(w[:2]) in self.two:
            return self.two[' '.join(w[:2])]
        if w and len(w[0]) >= 4 and len(set(self.one.get(w[0], []))) == 1:
            return self.one[w[0]][0]
        if w and len(self.one.get(w[0], [])) == 2 and w[0] in ('ALPHABET',):
            return self.one[w[0]][0]
        return None


def name_index():
    return NameIndex()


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
    names = name_index()
    funds, flows = [], {}
    for label, cik, word in FUNDS:
        sub = get_json(f'https://data.sec.gov/submissions/CIK{cik}.json')
        if not sub or word not in (sub.get('name') or '').upper():
            print('atlandı (ad uyuşmadı ya da yok):', label, sub and sub.get('name'))
            continue
        r = sub['filings']['recent']
        latest = {}
        for i, f in enumerate(r['form']):
            if f != '13F-HR':
                continue
            rec = (r['reportDate'][i], r['accessionNumber'][i], r['filingDate'][i])
            if rec[0] not in latest or rec[2] > latest[rec[0]][2]:
                latest[rec[0]] = rec  # one filing per quarter: the most recent one
        f13 = sorted(latest.values(), reverse=True)
        if len(f13) < 2:
            continue
        try:
            cur, old = holdings(cik, f13[0][1]), holdings(cik, f13[1][1])
        except Exception as e:
            print(label, 'okunamadı:', str(e)[:120])
            continue
        if not cur or old is None:
            continue
        # Values switched from thousands to dollars in 2023 filings; compare shares, report value as the share of the portfolio.
        tot = sum(x['value'] for x in cur.values()) or 1
        tot_old = sum(x['value'] for x in old.values()) or 1
        changes = []
        for cu in set(cur) | set(old):
            a, b = cur.get(cu), old.get(cu)
            sa, sb = (a or {}).get('shares', 0), (b or {}).get('shares', 0)
            kind = 'yeni' if not b else 'çıkış' if not a else 'artırdı' if sa > sb * 1.05 else 'azalttı' if sa < sb * 0.95 else None
            if not kind:
                continue
            nm = (a or b)['name']
            sym = names.get(norm(nm))
            changes.append({'name': nm, 's': sym, 'kind': kind, 'chg': clean(sa / sb - 1, 3) if sa and sb else None,
                            'weight': clean((a or {}).get('value', 0) / tot, 4), 'prevWeight': clean((b or {}).get('value', 0) / tot_old, 4)})
            if sym and kind in ('yeni', 'artırdı', 'azalttı', 'çıkış'):
                fl = flows.setdefault(sym, {'buy': [], 'sell': []})
                (fl['buy'] if kind in ('yeni', 'artırdı') else fl['sell']).append(label.split(' (')[0])
        top = sorted(cur.values(), key=lambda x: -x['value'])[:10]
        funds.append({'label': label, 'cik': cik, 'period': f13[0][0], 'prevPeriod': f13[1][0], 'filed': f13[0][2], 'positions': len(cur),
                      'url': f'https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=13F-HR',
                      'top': [{'name': x['name'], 's': names.get(norm(x['name'])), 'weight': clean(x['value'] / tot, 4)} for x in top],
                      'changes': sorted(changes, key=lambda c: -max(c['weight'] or 0, c['prevWeight'] or 0))[:40]})
        print(f"{label}: {f13[0][0]} vs {f13[1][0]}, {len(cur)} pozisyon, {len(changes)} değişiklik")
    if not funds and prev:
        print('Hiç fon okunamadı; önceki dosya korunuyor.')
        return
    save('institutions.json', {'generated': now_iso(), 'source': 'SEC EDGAR 13F-HR', 'funds': funds,
                               'flows': {s: {'buy': sorted(set(v['buy'])), 'sell': sorted(set(v['sell']))} for s, v in flows.items()}})


if __name__ == '__main__':
    main()
