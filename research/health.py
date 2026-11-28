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

TITLE = 'Veri sağlığı'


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

    def check(name, ok, detail, warn_only=False):
        checks.append({'name': name, 'status': 'ok' if ok else ('uyarı' if warn_only else 'hata'), 'detail': detail})

    prices = load('prices.json') or {}
    pc = prices.get('companies', {})
    check('Fiyat kapsamı', len(pc) >= 0.98 * len(members), f'{len(pc)}/{len(members)} üye fiyatlı')
    lag = (date.today() - date.fromisoformat(prices['asOf'])).days if prices.get('asOf') else 99
    check('Fiyat tazeliği', lag <= 4, f"son kapanış {prices.get('asOf')} ({lag} gün önce)")
    fund = load('fundamentals.json') or {}
    fc = fund.get('companies', {})
    with_annual = sum(1 for x in fc.values() if x.get('annual'))
    check('Mali tablo kapsamı', with_annual >= 0.95 * len(members), f'{with_annual}/{len(members)} üyede yıllık tablo')
    thin = [s for s, x in fc.items() if not (x.get('info') or {}).get('marketCap')]
    check('Değerleme alanları', len(thin) <= 5, f'{len(thin)} kayıtta piyasa değeri yok' + (': ' + ', '.join(thin[:10]) if thin else ''))
    old = sum(1 for x in fc.values() if (age_days(x.get('fetched')) or 99) > 14)
    check('Mali tablo tazeliği', old <= 25, f'{old} kayıt 14 günden eski', warn_only=True)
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
    check('SEC içeriden alımlar', bool(ins), f"{len(ins['tx'])} işlem, son tarama {ins['generated'][:10]}" if ins else 'SEC_USER_AGENT eklenince gelir', warn_only=True)
    check('SEC 13F', bool(inst), f"{len(inst['funds'])} fon, son dönem {inst['funds'][0]['period'] if inst['funds'] else '–'}" if inst else 'SEC_USER_AGENT eklenince gelir', warn_only=True)
    bt = load('backtest.json') or {}
    check('Backtest', len(bt.get('strategies', [])) >= 7, f"{len(bt.get('strategies', []))} strateji, son ay {(bt.get('dates') or ['–'])[-1]}", warn_only=True)
    rg = load('regime.json') or {}
    check('Piyasa rejimi', bool(rg.get('label')), f"{rg.get('label')} (puan {rg.get('score')})", warn_only=True)
    pr = load('pairs.json') or {}
    check('Çift taraması', 'pairs' in pr, f"{pr.get('tested', 0)} çift test edildi, {len(pr.get('pairs', []))} geçti", warn_only=True)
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
    if compared:
        check('İkinci kaynak fiyat karşılaştırması', len(mism) <= max(2, compared // 50),
              f'{compared} karşılaştırma, {len(mism)} fark >%1' + (': ' + '; '.join(mism[:8]) if mism else ''))
    else:
        check('İkinci kaynak fiyat karşılaştırması', True, 'anahtar tanımlı değil; karşılaştırma yapılmadı', warn_only=True)
    for name, info in (extras.get('providers') or {}).items():
        check(f'Sağlayıcı: {name}', info.get('ok'), info.get('error') or f"{info.get('count')} kayıt", warn_only=True)
    failing = [c for c in checks if c['status'] == 'hata']
    save('health.json', {'generated': now_iso(), 'ok': not failing, 'checks': checks}, indent=1)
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
