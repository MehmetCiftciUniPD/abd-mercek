"""Refresh the S&P 500 member list (data/universe.json) from Wikipedia.

Yahoo uses '-' where the index list uses '.' (BRK.B -> BRK-B); both are kept.
"""
import io
import urllib.request

import pandas as pd

from common import now_iso, save, envelope

URL = 'https://en.wikipedia.org/wiki/List_of_S%26P_500_companies'


def main():
    req = urllib.request.Request(URL, headers={'User-Agent': 'Mozilla/5.0 (research script)'})
    html = urllib.request.urlopen(req, timeout=60).read().decode()
    table = pd.read_html(io.StringIO(html), attrs={'id': 'constituents'})[0]
    rows = []
    for r in table.itertuples(index=False):
        sym = str(r[0]).strip()
        rows.append({'symbol': sym, 'yahoo': sym.replace('.', '-'), 'name': str(r[1]).strip(),
                     'sector': str(r[2]).strip(), 'industry': str(r[3]).strip(),
                     'hq': str(r[4]).strip(), 'added': str(r[5]).strip() if str(r[5]) != 'nan' else None,
                     'cik': str(r[6]).zfill(10) if str(r[6]) != 'nan' else None})
    if len(rows) < 480:
        raise SystemExit(f'Only {len(rows)} members parsed; refusing to overwrite.')
    save('universe.json', {**envelope(as_of=now_iso()[:10], sources=[URL], coverage={'companies': len(rows)}, methodology='universe@1',
                                      limitations=['Bugünkü üyeler; geçmiş üyelik membership.json içinde.']),
                           'source': URL, 'retrieved': now_iso(), 'count': len(rows), 'members': rows}, indent=1)
    print(f'{len(rows)} members')


if __name__ == '__main__':
    main()
