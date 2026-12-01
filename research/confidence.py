"""Data-confidence score per company (0-100), the same scale as BIST's validate-sources.py.

Components (weights as on BIST):
  completeness 25  share of core items present in the latest annual statement
  freshness    25  age of the latest quarterly period end and of the price
  crossSource  30  agreement with a second source. SEC Company Facts needs SEC_USER_AGENT, which is
                   not set, so no company is compared: 0.6 and the reason is stated (as on BIST
                   when KAP has no summary). Not scored as agreement.
  accounting   20  internal consistency of Yahoo's own figures: assets = liabilities + equity
                   (minority interests can explain a few percent), and Yahoo's market cap against
                   close x shares outstanding.
Missing inputs lower the component; nothing is filled in. Writes data/confidence.json
(nasdaq-confidence.json with MERCEK_UNIVERSE=nasdaq) with the data contract.
"""
from datetime import date

import contract
from common import UNIVERSE, load, now_iso, save

WEIGHTS = {'completeness': 25, 'freshness': 25, 'crossSource': 30, 'accounting': 20}
CORE = ('revenue', 'netIncome', 'assets', 'liabilities', 'equity', 'cash', 'ocf', 'sharesOut')
IDENTITY_OK, IDENTITY_MINOR = 0.02, 0.10
MCAP_OK = 0.05


def age_days(iso, today):
    try:
        return (today - date.fromisoformat(str(iso)[:10])).days
    except (TypeError, ValueError):
        return None


def score(company, price, today):
    parts, reasons = {}, []
    annual = company.get('annual') or {}
    latest = annual[max(annual)] if annual else {}
    present = sum(1 for k in CORE if latest.get(k) is not None)
    parts['completeness'] = present / len(CORE)
    if present < len(CORE):
        reasons.append(f'son yıllık tabloda {len(CORE) - present} temel kalem eksik')

    quarters = company.get('quarterly') or {}
    q_age = age_days(max(quarters), today) if quarters else None
    fresh = 0.0 if q_age is None else 1.0 if q_age <= 135 else 0.6 if q_age <= 200 else 0.2
    if q_age is None:
        reasons.append('çeyrek tablo yok')
    elif q_age > 135:
        reasons.append(f'son çeyrek {q_age} gün önce bitti')
    p_age = age_days((price or {}).get('date'), today)
    if p_age is None or p_age > 7:
        fresh *= 0.5
        reasons.append('fiyat yok' if p_age is None else f'fiyat {p_age} günlük')
    parts['freshness'] = fresh

    parts['crossSource'] = 0.6
    reasons.append('ikinci kaynakla karşılaştırılamadı (SEC verisi yapılandırılmadı)')

    checks = []
    a, l, e = latest.get('assets'), latest.get('liabilities'), latest.get('equity')
    if None not in (a, l, e) and a:
        gap = abs(a - l - e) / abs(a)
        checks.append(1.0 if gap <= IDENTITY_OK else 0.7 if gap <= IDENTITY_MINOR else 0.0)
        if gap > IDENTITY_OK:
            reasons.append(f'varlıklar ≠ yükümlülükler + özkaynak (%{gap * 100:.1f} fark'
                           + ('; azınlık payı olabilir)' if gap <= IDENTITY_MINOR else ')'))
    info = company.get('info') or {}
    mcap, sh, close = info.get('marketCap'), info.get('sharesOutstanding'), (price or {}).get('close')
    same_ccy = (info.get('currency') or 'USD') == 'USD'
    if mcap and sh and close and same_ccy:
        gap = abs(close * sh / mcap - 1)
        # A gap is often several share classes (Yahoo's market cap covers all of them): uncertain, not wrong.
        checks.append(1.0 if gap <= MCAP_OK else 0.5)
        if gap > MCAP_OK:
            reasons.append(f'piyasa değeri fiyat × pay sayısından %{gap * 100:.0f} farklı (çok sınıflı pay olabilir)')
    if checks:
        parts['accounting'] = sum(checks) / len(checks)
    else:
        parts['accounting'] = 0.5
        reasons.append('iç tutarlılık sınanamadı')
    total = round(sum(WEIGHTS[k] * v for k, v in parts.items()))
    return {'score': total, 'parts': {k: round(v, 3) for k, v in parts.items()}, 'reasons': reasons}


def main():
    fund = (load('fundamentals.json') or {}).get('companies', {})
    prices = (load('prices.json') or {}).get('companies', {})
    today = date.today()
    out = {s: score(c, prices.get(s), today) for s, c in sorted(fund.items())}
    scores = sorted(v['score'] for v in out.values())
    market = 'US-NASDAQ' if UNIVERSE == 'nasdaq' else 'US'
    newest = max((p.get('date') for p in prices.values() if p.get('date')), default=today.isoformat())
    doc = {**contract.envelope(market, as_of=newest, sources=['Yahoo Finance (yfinance) mali tablolar ve fiyat'],
                               coverage={'companies': len(out), 'below60': sum(s < 60 for s in scores)},
                               validation='partial', methodology='confidence@1',
                               limitations=['İkinci kaynak (SEC) karşılaştırması yok; puan en fazla 88 olabilir.',
                                            'İç tutarlılık Yahoo verisinin kendi içindedir; doğruluğu kanıtlamaz.']),
           'generated': now_iso(), 'weights': WEIGHTS, 'median': scores[len(scores) // 2] if scores else None,
           'companies': out}
    save('confidence.json', doc)
    print(f"{len(out)} şirket · ortanca {doc['median']} · <60: {doc['coverage']['below60']} · "
          f"en düşük: {', '.join(f'{s} {v['score']}' for s, v in sorted(out.items(), key=lambda kv: kv[1]['score'])[:5])}")


if __name__ == '__main__':
    main()
