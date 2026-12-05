"""Data health check (data/health.json): coverage, staleness and cross-source price agreement.

With --issue (in GitHub Actions, GH_TOKEN set) a failing check opens or
updates one issue titled "Veri sağlığı" and closes it again when all pass.
"""
import argparse
import json
import os
import subprocess
from datetime import date, datetime, timezone

from common import load, now_iso, num, save
import contract

TITLE = 'Veri sağlığı'


# Statuses: ok, uyarı (warning), hata (error, opens the issue) and two that are
# neither pass nor fail: a check that did not run, and one waiting for a setting.
NOT_VERIFIED = 'doğrulanmadı'
CONFIG_REQUIRED = 'yapılandırma gerekli'
# A 10-K is due 60-90 days after the fiscal year, a 10-Q 40-45 days after the
# quarter: the latest quarter of a company that files on time is at most ~180
# days old even with an off-calendar fiscal year.
PERIOD_STALE_DAYS = 180


def period_freshness(companies, members, today):
    """(ok, detail) from the latest reported quarter end, not from when it was collected."""
    ages = {}
    for s in members:
        quarters = (companies.get(s) or {}).get('quarterly') or {}
        if quarters:
            ages[s] = (today - date.fromisoformat(max(quarters)[:10])).days
    stale = sorted(s for s, a in ages.items() if a > PERIOD_STALE_DAYS)
    missing = len(members) - len(ages)
    median = sorted(ages.values())[len(ages) // 2] if ages else None
    ok = len(stale) + missing <= max(5, len(members) // 50)
    detail = (f'son çeyrek ortanca {median} gün önce; {len(stale)} şirkette {PERIOD_STALE_DAYS} günden eski'
              + (': ' + ', '.join(stale[:10]) if stale else '') + (f'; {missing} şirkette çeyreklik tablo yok' if missing else ''))
    return ok, detail


def secondary_status(compared, mismatches):
    """(status, detail) of the second-source price comparison; never ok when nothing was compared."""
    if not compared:
        return NOT_VERIFIED, 'ikinci kaynak anahtarı tanımlı değil; karşılaştırma yapılmadı'
    ok = len(mismatches) <= max(2, compared // 50)
    return ('ok' if ok else 'uyarı'), f'{compared} karşılaştırma, {len(mismatches)} fark >%1' + (': ' + '; '.join(mismatches[:8]) if mismatches else '')


def price_history(prices):
    """(ok, detail) naming the members without a usable price history and the series kept from an earlier run
    because Yahoo dropped them (prices.keep_history): the coverage ratio alone hides a few lost members."""
    gaps = [g['symbol'] for g in prices.get('gaps', [])]
    kept = [f"{k['ticker']} ({k['last']}'e kadar)" for k in prices.get('historyKept', [])]
    names = lambda xs: ', '.join(xs[:10]) + (f' +{len(xs) - 10}' if len(xs) > 10 else '')
    parts = ([f"fiyat geçmişi kullanılamayan üye: {names(gaps)}"] if gaps else []) + \
            ([f"Yahoo geçmişi düşürdü, önceki seri korundu: {names(kept)}"] if kept else [])
    return not gaps and not kept, '; '.join(parts) or 'her üyenin fiyat geçmişi tam'


def age_days(iso):
    if not iso:
        return None
    d = datetime.fromisoformat(iso.replace('Z', '+00:00'))
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - d).total_seconds() / 86400


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--issue', action='store_true')
    args = ap.parse_args()
    uni = load('universe.json')
    members = [m['symbol'] for m in uni['members']]
    checks = []

    def check(name, ok, detail, warn_only=False, status=None):
        checks.append({'name': name, 'status': status or ('ok' if ok else ('uyarı' if warn_only else 'hata')), 'detail': detail})

    prices = load('prices.json') or {}
    pc = prices.get('companies', {})
    check('Fiyat kapsamı', len(pc) >= 0.98 * len(members), f'{len(pc)}/{len(members)} üye fiyatlı')
    lag = (date.today() - date.fromisoformat(prices['asOf'])).days if prices.get('asOf') else 99
    check('Fiyat geçmişi', *price_history(prices), warn_only=True)
    check('Fiyat tazeliği', lag <= 4, f"son kapanış {prices.get('asOf')} ({lag} gün önce)")
    for uni, label in (('sp500', 'Fiyat denetimi'), ('nasdaq', 'Fiyat denetimi (Nasdaq)')):
        anomalies = load('price-anomalies.json', universe=uni)
        uni_prices = prices if uni == 'sp500' else (load('prices.json', universe='nasdaq') or {})
        if anomalies is None:
            if uni == 'sp500' or uni_prices:
                check(label, False, 'price-anomalies.json yok (prices.py yazar)', warn_only=True)
            continue
        recent = sorted(t for t, v in anomalies.get('companies', {}).items()
                        if any((date.today() - date.fromisoformat(x.get('to', x['d']))).days <= 365 for x in v.get('flags', [])))
        uncut = sorted(t for t, v in anomalies.get('companies', {}).items() if not v.get('cut'))
        fresh = anomalies.get('asOf') == uni_prices.get('asOf')
        check(label, not recent and not uncut and fresh,
              f"{len(anomalies.get('companies', {}))} hisse işaretli, kesilenler son işaretten sonra başlıyor"
              + (f"; son bir yılda: {', '.join(recent[:10])}" if recent else '')
              + (f"; Yahoo kaydı olmayan bölünme benzeri sıçrama (kesilmedi, incelenmeli): {', '.join(uncut[:10])}" if uncut else '')
              + ('' if fresh else f"; denetim {anomalies.get('asOf')} tarihli"), warn_only=True)
    for uni, label in (('sp500', 'Mali tablo sürümleri'), ('nasdaq', 'Mali tablo sürümleri (Nasdaq)')):
        vint = load('statement-vintages.json', universe=uni)
        expected = (load('fundamentals.json', universe=uni) or {}).get('vintagesStarted')
        if vint is None or (expected and (vint.get('started') or '9') > expected):
            if vint is not None or expected or uni == 'sp500':
                check(label, False, f"sürüm deposu {'kayıp' if expected else 'yok'} ({expected or 'fundamentals.py yazar'} tarihinden beri bekleniyor)",
                      warn_only=not expected)
            continue
        cov = vint.get('coverage') or {}
        last = (vint.get('lastRun') or {}).get('at', '')[:10]
        age = (date.today() - date.fromisoformat(last)).days if last else 99
        check(label, age <= 8 and bool(cov.get('periods')),
              f"{cov.get('companies')} şirket, {cov.get('periods')} dönem, {cov.get('versions')} sürüm ({cov.get('revisedVersions')} düzeltme); "
              f"{vint.get('started')} tarihinden beri, son kayıt {last or 'yok'}", warn_only=True)
    fund = load('fundamentals.json') or {}
    fc = fund.get('companies', {})
    with_annual = sum(1 for x in fc.values() if x.get('annual'))
    check('Mali tablo kapsamı', with_annual >= 0.95 * len(members), f'{with_annual}/{len(members)} üyede yıllık tablo')
    thin = [s for s, x in fc.items() if not (x.get('info') or {}).get('marketCap')]
    check('Değerleme alanları', len(thin) <= 5, f'{len(thin)} kayıtta piyasa değeri yok' + (': ' + ', '.join(thin[:10]) if thin else ''))
    old = sum(1 for x in fc.values() if (age_days(x.get('fetched')) or 99) > 14)
    check('Mali tablo toplama tazeliği', old <= 25, f'{old} kayıt 14 günden önce toplandı', warn_only=True)
    check('Raporlama dönemi tazeliği', *period_freshness(fc, members, date.today()), warn_only=True)
    sc = (load('scorecard.json') or {}).get('companies', {})
    check('Skor kartı', len(sc) >= 0.95 * len(members), f"{len(sc)} şirket; bileşik skor {sum(1 for x in sc.values() if x.get('composite') is not None)}")
    macro = load('macro.json') or {}
    check('Makro seriler', not macro.get('gaps') and len(macro.get('series', {})) >= 20,
          f"{len(macro.get('series', {}))} seri, {len(macro.get('gaps', []))} eksik")
    fx = load('factors.json') or {}
    flag = (date.today() - date.fromisoformat(fx['window']['end'])).days if fx.get('window') else 999
    check('Fama-French', flag <= 75, f"pencere sonu {fx.get('window', {}).get('end')} ({flag} gün; kütüphane 1-2 ay gecikmeli)", warn_only=True)
    for name, label, min_n, key in (('risk.json', 'Risk ölçüleri', 480, 'companies'), ('earnings.json', 'Bilanço geçmişi', 450, 'companies'),
                                    ('options.json', 'Opsiyon verisi', 80, 'companies')):
        d = load(name) or {}
        n = len(d.get(key, {}))
        check(label, n >= min_n, f'{n} şirket' + (f"; {len(d.get('gaps', []))} eksik" if d.get('gaps') else ''), warn_only=True)
    nq = load('nasdaq-universe.json') or {}
    if nq:
        nqp = (load('prices.json', universe='nasdaq') or {}).get('companies', {})
        nqf = (load('fundamentals.json', universe='nasdaq') or {}).get('companies', {})
        n = len(nq.get('members', []))
        check('Nasdaq kapsamı', len(nqp) >= 0.9 * n and len(nqf) >= 0.8 * n, f'{n} şirket; {len(nqp)} fiyatlı, {len(nqf)} mali tablolu', warn_only=True)
    ins, inst = load('insiders.json'), load('institutions.json')
    need = 'SEC_USER_AGENT depo değişkeni tanımlı değil ya da SEC yanıt vermedi; veri yok'
    check('SEC içeriden alımlar', bool(ins), f"{len(ins['tx'])} işlem, son tarama {ins['generated'][:10]}" if ins else need,
          warn_only=True, status=None if ins else CONFIG_REQUIRED)
    check('SEC 13F', bool(inst), f"{len(inst['funds'])} fon, son dönem {inst['funds'][0]['period'] if inst['funds'] else '–'}" if inst else need,
          warn_only=True, status=None if inst else CONFIG_REQUIRED)
    bt = load('backtest.json') or {}
    check('Backtest', len(bt.get('strategies', [])) >= 7, f"{len(bt.get('strategies', []))} strateji, son ay {(bt.get('dates') or ['–'])[-1]}", warn_only=True)
    rg = load('regime.json') or {}
    check('Piyasa rejimi', bool(rg.get('label')), f"{rg.get('label')} (puan {rg.get('score')})", warn_only=True)
    pr = load('pairs.json') or {}
    check('Çift taraması', 'pairs' in pr, f"{pr.get('tested', 0)} çift test edildi, {pr.get('passing', 0)} çift FDR'den geçti, "
                                          f"{len(pr.get('pairs', []))} keşif amaçlı listede", warn_only=True)
    # Cross-source closes: compare on the same date only.
    extras = load('extras.json') or {}
    mism, compared = [], 0
    for prov, closes in (extras.get('closes') or {}).items():
        for s, x in closes.items():
            y = pc.get(s)
            if not y or x.get('d') != y['date'] or not num(x.get('c')):
                continue
            compared += 1
            diff = x['c'] / y['close'] - 1
            if abs(diff) > 0.01:
                mism.append(f'{s} {prov}: {x["c"]} / Yahoo {y["close"]} ({diff * 100:+.1f}%)')
    status, detail = secondary_status(compared, mism)
    check('İkinci kaynak fiyat karşılaştırması', status == 'ok', detail, status=status)
    for name, info in (extras.get('providers') or {}).items():
        check(f'Sağlayıcı: {name}', info.get('ok'), info.get('error') or f"{info.get('count')} kayıt", warn_only=True)
    failing = [c for c in checks if c['status'] == 'hata']
    meta = contract.envelope('US', as_of=date.today(), sources=['data/*.json (veri dalındaki kesitler)'],
                             coverage={'checks': len(checks), 'ok': sum(c['status'] == 'ok' for c in checks), 'errors': len(failing)},
                             validation='failed' if len(failing) > len(checks) / 4 else 'partial' if failing else 'passed',
                             methodology='health@2', limitations=['Tazelik ve boyut denetimidir; değerlerin doğruluğunu ölçmez.'])
    save('health.json', {**meta, 'generated': now_iso(), 'ok': not failing, 'checks': checks}, indent=1)
    for c in checks:
        print(f"[{c['status']}] {c['name']}: {c['detail']}")
    if args.issue and os.environ.get('GH_TOKEN'):
        body = '\n'.join(f"- **{c['status']}** {c['name']}: {c['detail']}" for c in checks)
        found = subprocess.run(['gh', 'issue', 'list', '--state', 'open', '--search', f'in:title "{TITLE}"', '--json', 'number'],
                               capture_output=True, text=True)
        nums = [x['number'] for x in json.loads(found.stdout or '[]')]
        if failing and not nums:
            subprocess.run(['gh', 'issue', 'create', '--title', TITLE, '--body', body], check=False)
        elif failing:
            subprocess.run(['gh', 'issue', 'comment', str(nums[0]), '--body', body], check=False)
        elif nums:
            subprocess.run(['gh', 'issue', 'close', str(nums[0]), '--comment', 'Tüm kontroller geçti.\n\n' + body], check=False)


if __name__ == '__main__':
    main()
