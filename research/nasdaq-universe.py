"""Nasdaq-listed companies outside the S&P 500 with a market value of at least $1 billion.

Sources: Nasdaq Trader's symbol directory (security type, test issues, ETFs,
listing status) and the nasdaq.com stock screener (market value, sector,
industry, country). Kept: common shares and ADRs that are not test issues,
ETFs, warrants, units, rights, preferred shares or notes, with normal
listing status, not already in the S&P 500, market value >= --min-cap.

Nasdaq's own sector names are mapped to the GICS names used for the S&P 500
so the same Turkish labels and sector rules apply; the mapping is
approximate (Nasdaq does not use GICS). If either source fails, the
previous list is kept.
"""
import argparse
import csv
import io
import json
import urllib.request

from common import load, now_iso, save, envelope

DIR = 'https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt'
SCREENER = 'https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&exchange=nasdaq&download=true'
SECTORS = {'Technology': 'Information Technology', 'Health Care': 'Health Care', 'Finance': 'Financials',
           'Consumer Discretionary': 'Consumer Discretionary', 'Industrials': 'Industrials', 'Real Estate': 'Real Estate',
           'Utilities': 'Utilities', 'Energy': 'Energy', 'Basic Materials': 'Materials', 'Telecommunications': 'Communication Services',
           'Consumer Staples': 'Consumer Staples'}
EXCLUDE = ('warrant', ' unit', 'units', ' right', 'rights', 'preferred', 'preference', ' notes', 'debenture', 'subordinate')


def other_security(name):
    """Not a company's common share or ADR: a warrant, note, preferred share (also as plain 'Depositary Shares': WAFDP) or fund.
    A fund is one by its own name: lenders such as ARCC and GBDC carry the type 'Closed End Fund' too and stay."""
    name = name.lower()
    return (any(x in name for x in EXCLUDE) or ('depositary shares' in name and 'american depositary' not in name)
            or name.split(' - ')[0].endswith(' fund'))


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (research script)', 'Accept': 'application/json, text/plain, */*'})
    return urllib.request.urlopen(req, timeout=90).read().decode('utf-8', 'replace')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--min-cap', type=float, default=1e9)
    args = ap.parse_args()
    sp = {m['symbol'] for m in load('universe.json', universe='sp500')['members']}
    try:
        listed = [r for r in csv.DictReader(io.StringIO(get(DIR)), delimiter='|') if r.get('Symbol') and not r['Symbol'].startswith('File Creation')]
        screen = json.loads(get(SCREENER))['data']['rows']
    except Exception as e:
        print('Kaynak alınamadı, önceki liste korunuyor:', str(e)[:160])
        return
    ok = {}
    for r in listed:
        if r['Test Issue'] != 'N' or r['ETF'] != 'N' or r['Financial Status'] not in ('N', ''):
            continue
        if other_security(r['Security Name']):
            continue
        ok[r['Symbol']] = r
    members = []
    for r in screen:
        s = r['symbol'].strip()
        if s not in ok or s in sp:
            continue
        try:
            cap = float(r.get('marketCap') or 0)
        except ValueError:
            cap = 0
        if cap < args.min_cap:
            continue
        members.append({'symbol': s, 'yahoo': s.replace('.', '-').replace('/', '-'), 'name': r.get('name') or ok[s]['Security Name'],
                        'sector': SECTORS.get(r.get('sector') or '', 'Other'), 'industry': r.get('industry') or '',
                        'hq': r.get('country') or '', 'added': None, 'cik': None, 'screenCap': round(cap / 1e6)})
    if len(members) < 300:
        print(f'Yalnızca {len(members)} şirket bulundu; önceki liste korunuyor.')
        return
    members.sort(key=lambda m: -m['screenCap'])
    save('nasdaq-universe.json', {**envelope(as_of=now_iso()[:10], sources=[DIR, 'nasdaq.com screener'], coverage={'companies': len(members)},
                                            methodology='nasdaq-universe@1', shared=True,
                                            limitations=['Bugünkü liste; geçmiş üyelik yok. Sektörler GICS adlarına yaklaşık eşlenir.']),
                                  'source': [DIR, 'nasdaq.com screener'], 'retrieved': now_iso(), 'minCap': args.min_cap,
                                  'note': 'Sektörler Nasdaq sınıflamasından GICS adlarına yaklaşık eşlenmiştir.',
                                  'count': len(members), 'members': members}, indent=1)
    print(f'{len(members)} Nasdaq companies >= ${args.min_cap / 1e9:g}B outside the S&P 500')


if __name__ == '__main__':
    main()
