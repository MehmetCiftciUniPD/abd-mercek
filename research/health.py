"""Data health check (data/health.json): coverage, staleness and cross-source price agreement.

With --issue (in GitHub Actions, GH_TOKEN set) a failing check opens or
updates one issue titled "Veri sağlığı" and closes it again when all pass.
"""
import argparse
import json
import os
import subprocess
from datetime import date, datetime, timedelta, timezone

from common import load, now_iso, num, save
import contract
import vintages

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


# A row the source used to return and no longer does (2026-12-05: Yahoo stopped sending EPS and average shares for
# every symbol, and it went unnoticed for three days): among records fetched in the last DROP_DAYS days, the share of
# figures the version store knows for the same period that came back empty (null, or filled from the store: `held`).
DROP_DAYS = 7
DROP_SHARE = 0.1
DROP_MIN = 20


def dropped_rows(companies, store, today):
    """(status, detail): fields that recent retrievals lack although earlier ones of the same periods had them.

    Judged per retrieval day, so a bad day is not diluted by the good days around it. A stored period that is newer
    than the record's oldest period but missing from the record (dropped, e.g. too few rows left to keep it) counts
    as lost for every field the store knows. With nothing to compare the check is not verified, never ok."""
    known, lost = {}, {}
    for sym, rec in companies.items():
        try:
            fetched = date.fromisoformat((rec.get('fetched') or '')[:10])
        except ValueError:
            continue
        if (today - fetched).days > DROP_DAYS:
            continue
        day = fetched.isoformat()
        held = rec.get('held') or {}
        for kind in vintages.KINDS:
            have = rec.get(kind) or {}
            if not have:
                continue
            for period, versions in ((store.get(sym) or {}).get(kind) or {}).items():
                if period < min(have):
                    continue
                vals = have.get(period) or {}
                marks = (held.get(kind) or {}).get(period) or {}
                for k in vintages.current(versions):
                    known.setdefault(day, {}).setdefault(k, 0)
                    known[day][k] += 1
                    if vals.get(k) is None or k in marks:
                        lost.setdefault(day, {}).setdefault(k, 0)
                        lost[day][k] += 1
    bad = {}
    for day, fields in known.items():
        for k, n in fields.items():
            share = lost.get(day, {}).get(k, 0) / n
            if n >= DROP_MIN and share > DROP_SHARE and share > bad.get(k, (0, ''))[0]:
                bad[k] = (share, day)
    judged = sum(1 for fields in known.values() if any(n >= DROP_MIN for n in fields.values()))
    if not judged:
        return NOT_VERIFIED, f'son {DROP_DAYS} günde karşılaştırılacak kadar yeni alım yok'
    if not bad:
        return 'ok', f'son {DROP_DAYS} günün {judged} alım gününde önceki alımlarda olan satırlar geliyor'
    return 'uyarı', ', '.join(f'{k} %{100 * v[0]:.0f} ({v[1]})' for k, v in sorted(bad.items())) + \
        ' boş geldi (önceki alımlarda vardı; en kötü alım günü)'


def old_year(scores):
    """(ok, detail): companies whose ratios rest on a fiscal year although a balance sheet of two or more later quarters
    is there, i.e. four quarters in a row could not be added up (missing_quarter.py fills one that Yahoo leaves out)."""
    late = sorted(s for s, c in scores.items() if str(c.get('basis', '')).startswith('FY ') and c.get('balance')
                  and (date.fromisoformat(c['balance']) - date.fromisoformat(c['basis'][3:])).days >= 150)
    # 4%: a few dozen foreign companies on Nasdaq report half-years only and always stay on their fiscal year
    return len(late) <= 0.04 * max(len(scores), 1), f"{len(late)} şirkette son dört çeyrek toplanamadı, oranlar son mali yıldan" + (': ' + ', '.join(late[:12]) if late else '')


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


# Outputs of the steps that run with continue-on-error in update.yml: a step that fails leaves its previous file in
# place, and the size checks above still pass, so a silently failing step went unseen (2026-12-13). Every one of these
# is rewritten on every run after prices.py (the gate step), so a file older than this run's prices.json was not
# rewritten this run (warning), and one older than MAX_STEP_AGE days has failed for several runs (error).
# (file, universe); nasdaq-universe.json is written only by the Saturday duty and has its own limit.
STEP_OUTPUTS = [(f, 'sp500') for f in ('fundamentals.json', 'price-history.json', 'macro.json', 'factors.json', 'risk.json', 'smc.json',
                                       'returns.json', 'regime.json', 'sector-macro.json', 'membership.json', 'backtest.json',
                                       'pairs.json', 'earnings.json', 'options.json', 'extras.json', 'scorecard.json',
                                       'confidence.json')] + \
               [(f, 'nasdaq') for f in ('prices.json', 'fundamentals.json', 'factors.json', 'risk.json', 'smc.json', 'returns.json',
                                        'earnings.json', 'scorecard.json', 'confidence.json')]
MAX_STEP_AGE = 5      # days; the longest normal gap (Saturday duty to a late Monday close run) is about 2.7 days
AGE_ONLY = ('universe.json',)   # continue-on-error, but written before prices.json: checked for age only
MAX_WEEKLY_AGE = 9    # nasdaq-universe.json (Saturday duty)


def stamp(doc):
    """When a file was written (its contract envelope's generatedAt), as an aware datetime; None when unknown."""
    iso = (doc or {}).get('generatedAt') or (doc or {}).get('generated')
    try:
        d = datetime.fromisoformat(iso.replace('Z', '+00:00'))
    except (AttributeError, TypeError, ValueError):     # missing or malformed: reported as 'tarih yok', never a crash
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def step_freshness(docs, run_start, now, weekly=None):
    """(status, detail) for the step outputs. docs maps a display name to the loaded file (None when missing);
    run_start is this run's prices.json write time. weekly is the Saturday-only file, checked against its own limit."""
    old, skipped = [], []
    for name, doc in docs.items():
        t = stamp(doc)
        age = (now - t).total_seconds() / 86400 if t else None
        if age is None or age > MAX_STEP_AGE:
            old.append(f"{name} ({'yok' if doc is None else 'tarih yok' if t is None else f'{age:.1f} gün'})")
        elif run_start and name not in AGE_ONLY and t < run_start - timedelta(minutes=5):
            skipped.append(f"{name} ({t.astimezone(timezone.utc):%Y-%m-%d %H:%M} UTC)")
    if weekly is not None:
        name, doc = weekly
        t = stamp(doc)
        age = (now - t).total_seconds() / 86400 if t else None
        if age is None or age > MAX_WEEKLY_AGE:
            old.append(f"{name} ({'tarih yok' if t is None else f'{age:.1f} gün'}; cumartesi görevi)")
    parts = ([f"{MAX_STEP_AGE} günden eski ya da eksik (adım birkaç çalışmadır başarısız): {', '.join(old)}"] if old else []) + \
            ([f"bu çalışmada yeniden yazılmadı (adım hata vermiş olabilir): {', '.join(skipped)}"] if skipped else [])
    status = 'hata' if old else 'uyarı' if skipped else 'ok'
    return status, '; '.join(parts) or f'{len(docs)} adım çıktısı bu çalışmada yeniden yazıldı'


def sec_status(doc, limit):
    """The SEC step may fail without stopping the run; a file that is no longer rewritten is a warning."""
    if not doc:
        return CONFIG_REQUIRED
    age = age_days(doc.get('generated'))
    return 'ok' if age is not None and age <= limit else 'uyarı'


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
    for uni, label in (('sp500', 'Fiyatsız seans çubuğu'), ('nasdaq', 'Fiyatsız seans çubuğu (Nasdaq)')):
        doc = prices if uni == 'sp500' else load('prices.json', universe='nasdaq')
        if doc is None:
            continue
        bars = doc.get('unpricedBars') or []
        check(label, not bars,
              'Yahoo ' + ', '.join(f"{b['date']} çubuğunu fiyatsız döndürdü ({b['priced']}/{b['members']} üye fiyatlı)" for b in bars)
              + f"; doldurulmadı, son kapanış {doc.get('asOf')}" if bars else 'son 10 seansta fiyatsız çubuk yok',
              warn_only=True)
        quoted = doc.get('quoteCloses')
        if quoted:
            lost, div = quoted['missing'], quoted['exDividend']
            check(label.replace('Fiyatsız seans çubuğu', 'Kapanış kaynağı'), len(lost) <= 0.02 * (quoted['priced'] + len(lost)),
                  f"Yahoo {quoted['date']} günlük çubuğunu fiyatsız verdi; {quoted['priced']} kapanış Yahoo'nun aynı günkü son resmî fiyatından alındı"
                  + (f"; temettü hak düşümü olan {len(div)} hisse boş ({', '.join(div[:8])})" if div else '')
                  + (f"; okunamayan {len(lost)} hisse boş ({', '.join(lost[:8])})" if lost else ''), warn_only=True)
        absent = doc.get('absentSessions')
        if absent is None:      # prices written before the check existed: nothing to say
            continue
        check(label.replace('Fiyatsız seans çubuğu', 'Eksik seans'), not absent,
              'Yahoo ' + ', '.join(absent) + ' seansının çubuğunu vermedi (takvimde olmayan bir tatil de olabilir); doldurulmadı'
              if absent else 'son 10 seansın hepsi var', warn_only=True)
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
        recent = (load('fundamentals.json', universe=uni) or {}).get('companies', {})
        status, detail = dropped_rows(recent, vint.get('companies') or {}, date.today())
        check('Kaynak satırları' + (' (Nasdaq)' if uni == 'nasdaq' else ''), status == 'ok', detail, status=status)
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
    check('Son dört çeyrek', *old_year(sc), warn_only=True)
    nasdaq_scores = (load('scorecard.json', universe='nasdaq') or {}).get('companies', {})
    if nasdaq_scores:
        check('Son dört çeyrek (Nasdaq)', *old_year(nasdaq_scores), warn_only=True)
    macro = load('macro.json') or {}
    check('Makro seriler', not macro.get('gaps') and len(macro.get('series', {})) >= 20,
          f"{len(macro.get('series', {}))} seri, {len(macro.get('gaps', []))} eksik")
    fx = load('factors.json') or {}
    flag = (date.today() - date.fromisoformat(fx['window']['end'])).days if fx.get('window') else 999
    check('Fama-French', flag <= 75, f"pencere sonu {fx.get('window', {}).get('end')} ({flag} gün; kütüphane 1-2 ay gecikmeli)", warn_only=True)
    for name, label, min_n, key in (('risk.json', 'Risk ölçüleri', 480, 'companies'), ('earnings.json', 'Bilanço geçmişi', 450, 'companies'),
                                    ('options.json', 'Opsiyon verisi', 80, 'companies'),
                                    ('smc.json', 'Smart money okuması', 450, 'companies')):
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
    check('SEC içeriden alımlar', bool(ins), f"{len(ins['tx'])} işlem, son tarama {ins['generated'][:10]}, " + (f"{ins['from']} tarihinden beri kesintisiz" if ins.get('from') else 'en yeni günler okunamadı') if ins else need,
          warn_only=True, status='uyarı' if ins and not ins.get('from') else sec_status(ins, MAX_STEP_AGE))
    check('SEC 13F', bool(inst), f"{len(inst['funds'])} fon, son dönem {inst['funds'][0]['period'] if inst['funds'] else '–'}" if inst else need,
          warn_only=True, status=sec_status(inst, MAX_WEEKLY_AGE))
    bt = load('backtest.json') or {}
    check('Backtest', len(bt.get('strategies', [])) >= 7, f"{len(bt.get('strategies', []))} strateji, son ay {(bt.get('dates') or ['–'])[-1]}", warn_only=True)
    rg = load('regime.json') or {}
    check('Piyasa rejimi', bool(rg.get('label')), f"{rg.get('label')} (puan {rg.get('score')})", warn_only=True)
    pr = load('pairs.json') or {}
    check('Çift taraması', 'pairs' in pr, f"{pr.get('tested', 0)} çift test edildi, {pr.get('passing', 0)} çift FDR'den geçti, "
                                          f"{len(pr.get('pairs', []))} keşif amaçlı listede", warn_only=True)
    nasdaq_on = bool(load('nasdaq-universe.json'))
    docs = {(f if u == 'sp500' else f'nasdaq-{f}'): load(f, universe=u) for f, u in STEP_OUTPUTS if u == 'sp500' or nasdaq_on}
    docs.update({f: load(f) for f in AGE_ONLY})
    status, detail = step_freshness(docs, stamp(prices), datetime.now(timezone.utc),
                                    weekly=('nasdaq-universe.json', load('nasdaq-universe.json')) if nasdaq_on else None)
    check('Adım çıktılarının tazeliği', status == 'ok', detail, status=status)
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
