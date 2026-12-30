"""What the site knows to be wrong or missing in one company's data, as checks that pass or do not.

The page used to show the score of confidence.py. It could not pass 88 (no second source) and it marked down sound
companies: assets above liabilities + equity are the outside owners' part (69 of 503), and a market value above
price x shares is a second share class (45). The page now says how many of these seven checks pass and names the
ones that do not. About the data, never about the share.

  1 core rows of the newest year and quarter     5 four quarters together, as reported (none derived or holding a year)
  2 the newest announced quarter is in the table 6 no row corrected or hidden because Yahoo's own rows contradict
  3 the price is of the site's last session      7 cash flow usable (customers' money, sold business, blank capex)
  4 the price history is whole

No figure is compared with a second source; the page says that next to the count. Called by site.py; writes nothing.
"""
from datetime import date

import common_profit
import confidence

TOTAL = 7
MAX_AGE = 200   # days after the period end by which every filer has reported the next one


def checks(company, card, price, as_of, kept=False, flagged=None):
    """{'ok', 'n', 'r'} for one company; None without a statement. kept: Yahoo dropped most of the history and the
    earlier run's was kept; flagged: price-anomalies entry of the share."""
    annual, quarters, card = company.get('annual') or {}, company.get('quarterly') or {}, card or {}
    if not annual and not quarters:
        return None
    r = []
    latest = annual[max(annual)] if annual else {}
    absent = sum(1 for k in confidence.CORE if latest.get(k) is None)
    if absent:
        r.append(f'son yıllık tabloda {absent} temel kalem eksik')
    elif quarters and (absent := sum(1 for k in confidence.CORE if quarters[max(quarters)].get(k) is None)):
        r.append(f'son çeyrek tablosunda {absent} temel kalem eksik')
    age = (date.fromisoformat(as_of) - date.fromisoformat(max(quarters)[:10])).days if quarters and as_of else None
    if not quarters:
        r.append('çeyrek tablo yok')
    elif company.get('newerQuarter') or card.get('newerQuarter'):
        r.append('açıklanan son çeyrek Yahoo tablolarında henüz yok')
    elif age is not None and age > MAX_AGE:
        r.append(f'son çeyrek {age} gün önce bitti')
    if not (price or {}).get('close') or (as_of and price.get('date') != as_of):
        r.append('son seansın kapanışı yok')
    if kept:
        r.append('Yahoo fiyat geçmişini eksik verdi, önceki geçmiş kullanılıyor')
    elif (flagged or {}).get('cut'):
        since = str(flagged.get('since') or '')[:10]
        r.append('fiyat geçmişi ' + (f'{since[8:]}.{since[5:7]}.{since[:4]} tarihinde başlıyor' if len(since) == 10 else 'kesik') + ', öncesi güvenilir değil')
    last = sorted(quarters)[-4:]
    if company.get('yearQuarter'):
        r.append('mali yılın son çeyreğinde yılın tutarı ya da farklı sınıflama var')
    elif str(card.get('basis') or '').startswith('FY') and card['basis'][3:] != str(max(quarters, default=''))[:10]:
        r.append('son dört çeyrek toplanamadı, oranlar son mali yıldan')
    elif any(q in (company.get('derivedQuarter') or {}) for q in last):
        r.append('Yahoo’nun vermediği bir çeyrek son 12 aydan hesaplandı')
    fixed = any(q in ((company.get(k) or {}).get('quarterly') or {}) for k in ('commonFixed', 'equityFixed', 'sheetFixed') for q in last)
    if card.get('debtUnknown'):
        r.append('son bilançoda borç eksik')
    elif fixed:
        r.append('Yahoo’nun çelişen bir satırı düzeltildi')
    elif any(q in (common_profit.eps_against(company).get('quarterly') or {}) for q in last):
        r.append('Yahoo’nun hisse başı kârı net kârıyla çelişiyor, gösterilmiyor')
    if card.get('clientMoney') or company.get('clientMoney'):
        r.append('nakit, müşterilerin parasını da içeriyor')
    elif card.get('fcfUnclear') or card.get('soldCashInside'):
        r.append('serbest nakit akışı net okunamıyor')
    return {'ok': TOTAL - len(r), 'n': TOTAL, 'r': r}
