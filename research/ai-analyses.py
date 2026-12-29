"""Pre-generate Turkish company analyses with a free OpenRouter model.

The key is read from OPENROUTER_API_KEY and never written anywhere. Results go
to data/ai-analyses.json and ship with the static site, so visitors need no
key. The prompt is built only from the repository's data files. An analysis
is regenerated when its fiscal year or TTM quarter changes, or after
--max-age days. Largest companies first; the free tier allows a limited
number of requests per day and the script resumes where it stopped.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

import common_profit
import contract
from common import DATA, envelope, load, num
from scorecard import older_basis

OUT = DATA / 'ai-analyses.json'
API = 'https://openrouter.ai/api/v1/chat/completions'
MODELS = ['nvidia/nemotron-3-ultra-550b-a55b:free', 'nvidia/nemotron-3.5-super-vl:free', 'google/gemma-4-31b-it:free']


class ProviderError(Exception):
    """OpenRouter answered without choices (an error object inside a 200 response)."""
    def __init__(self, code, message):
        super().__init__(f'{code} {message}')
        self.code, self.message = code, message
FIELDS = [('revenue', 'Hasılat'), ('grossProfit', 'Brüt kâr'), ('operating', 'Faaliyet kârı'), ('ebitda', 'FAVÖK'),
          ('netIncome', 'Net kâr'), ('eps', 'Seyreltilmiş HBK'), ('assets', 'Toplam varlıklar'), ('equity', 'Özkaynak'),
          ('debt', 'Toplam finansal borç'), ('cash', 'Nakit ve kısa vadeli yatırımlar'), ('ocf', 'İşletme nakit akışı'),
          ('capex', 'Yatırım harcaması'), ('fcf', 'Serbest nakit akışı'), ('dividends', 'Ödenen temettü'),
          ('buybacks', 'Hisse geri alımı'), ('sbc', 'Hisse bazlı ödeme')]
RULES = [
    'Titiz bir hisse senedi araştırma asistanısın. Türkçe yaz.',
    'YALNIZCA aşağıdaki sayıları kullan; dışarıdan rakam, haber veya olay ekleme; tutarlardan yeni tutar (fark, toplam) hesaplama. "eksik" kalemleri eksik olarak an, tahmin etme.',
    'Tutarlar milyon (raporlama para birimi) cinsindendir; HBK birim başınadır. Ödenen temettü, geri alım ve yatırım harcaması nakit çıkışı olduğu için eksi işaretlidir.',
    'Mali yıl sonu şirkete göre değişir; dönem başlığındaki tarihi kullan. TTM son dört çeyreğin toplamıdır.',
    'Biçim: "## Başlık" satırları ve "- " ile maddeler. Başlıklar: Özet, Büyüme, Kârlılık, Bilanço ve borç, Nakit üretimi ve hissedar getirisi, Değerleme ve fiyat, Riskler, Sırada neye bakmalı. 300-450 kelime. Tablo kullanma.',
    'Faktör maruziyetlerini (beta) yorumlarken t-istatistiği mutlak değeri 2\'nin altındaysa anlamlı olmadığını söyle.',
    'Gelecek dönem tahmini yapma. Al, sat, tut önerisi ve hedef fiyat verme; analist hedefini yalnızca verilmiş bir bilgi olarak an.',
]



def save(done):
    """The analyses (a map keyed by symbol) and their contract sidecar, ai-analyses.meta.json."""
    OUT.write_text(json.dumps(dict(sorted(done.items())), ensure_ascii=False, indent=1) + '\n')
    contract.write_sidecar(OUT, envelope(
        as_of=max(a['generatedAt'] for a in done.values())[:10], shared=True,
        sources=['OpenRouter ücretsiz modeller', 'Yahoo mali tabloları (fundamentals.json)'],
        coverage={'companies': len(done), 'models': len({a['model'] for a in done.values()})},
        validation='not_validated', methodology='ai-analyses@1',
        limitations=['Yapay zekâ metnidir; sayılar girdideki tablolardan alınır; 27.12.2026\'dan sonra yazılan metinlerde girdide olmayan rakam çoksa metin reddedilir. Yorumlar denetlenmez.',
                     'Her şirketin metni kendi üretim tarihindeki dönemlere dayanır; yatırım tavsiyesi değildir.']))

def fmt(v, d=1):
    return f'{v:,.{d}f}'.replace(',', ' ') if num(v) else 'eksik'


def given(v):
    return 'eksik' if v is None else v


def pct(v):
    return f'%{v * 100:.1f}' if num(v) else 'eksik'


def prompt(sym, m, f, p, sc, fx):
    info = f.get('info', {})
    cur = f.get('currency') or 'USD'
    lines = [f"Şirket: {sym} · {m['name']}", f"Sektör: {m['sector']} / {m['industry']}", f'Raporlama para birimi: {cur}']
    if p:
        lines.append(f"Fiyat ({p['date']}): {fmt(p['close'], 2)} USD; getiri 1 ay {pct(p.get('m1'))}, yılbaşından beri {pct(p.get('ytd'))}, "
                     f"1 yıl {pct(p.get('y1'))}, S&P 500'e göre 1 yıl {pct(p.get('relSpy'))}; yıllık oynaklık {pct(p.get('vol'))}, beta {fmt(p.get('beta'), 2)}, "
                     f"52 hafta aralığı {fmt(p.get('lo52'), 2)}-{fmt(p.get('hi52'), 2)}")
    lines.append(f"Piyasa değeri: {fmt((sc or {}).get('mcap') or (info['marketCap'] / 1e6 if info.get('marketCap') else None), 0)} milyon USD")
    if sc:
        lines.append('Oranlar (' + sc['basis'] + '): ' + ', '.join(f'{n}={v}' for n, v in [
            ('F/K', fmt(sc.get('pe'))), ('FD/FAVÖK', fmt(sc.get('evEbitda'))), ('PD/DD', fmt(sc.get('pb'), 2)),
            ('FCF getirisi', pct(sc.get('fcfYield'))), ('Temettü getirisi', pct(sc.get('divYield'))),
            ('Hissedar getirisi', pct(sc.get('shareholderYield'))), ('Brüt marj', pct(sc.get('grossMargin'))),
            ('Faaliyet marjı', pct(sc.get('opMargin'))), ('ROE', pct(sc.get('roe'))), ('ROIC', pct(sc.get('roic'))),
            ('Net borç/FAVÖK', fmt(sc.get('netDebtEbitda'), 2)), ('Faiz karşılama', fmt(sc.get('interestCover'))),
            ('Piotroski F', sc.get('fScore') if sc.get('fScore') is not None else 'eksik'), ('Altman Z', fmt(sc.get('altmanZ'), 2)),
            ('3 yıllık hasılat büyümesi (yıllık)', pct(sc.get('revCagr3'))),
            ('Sektör medyanına göre F/K', pct(sc.get('peVsSector')))]))
        lines.append(f"S&P 500 içinde yüzdelik sıra (0-100): değer {given(sc.get('value'))}, kalite {given(sc.get('quality'))}, momentum {given(sc.get('momentum'))}, düşük oynaklık {given(sc.get('lowVol'))}")
        if num(sc.get('discontinued')):
            lines.append(f"Not: net sonucun içinde durdurulan (satılan) faaliyetlerden {fmt(abs(sc['discontinued']))} milyon USD {'zarar' if sc['discontinued'] < 0 else 'kâr'} var; "
                         + ('F/K sürdürülen faaliyetlerin kârıyla hesaplandı.' if num(sc.get('pe')) else 'sürdürülen faaliyetlerin kârından F/K hesaplanamadığı için F/K eksik.')
                         + (f" ROE bu tutarı da içerir" + (f"; sürdürülen faaliyetlerle {pct(sc['roeContinuing'])} olurdu." if num(sc.get('roeContinuing')) else '.') if num(sc.get('roe')) else ''))
        if sc.get('debtUnknown'):
            lines.append('Not: son bilançoda borç tutarı bilinmiyor (kaynak yarım işlemiş); borçsuz ya da az borçlu olduğunu söyleme.')
        if sc.get('clientMoney'):
            lines.append('Not: bilançodaki nakdin çoğu müşterilere aittir; nakde ve nakit akışına dayanan oranlar hesaplanmadı. Net nakit pozisyonundan söz etme.')
        if num(sc.get('discontinuedCash')):
            lines.append(f"Not: FCF getirisi sürdürülen faaliyetlerin nakdiyle hesaplandı; tablodaki serbest nakit akışı durdurulan faaliyetlerden {fmt(sc['discontinuedCash'])} milyon USD içerir.")
        if num(sc.get('preferredShare')):
            lines.append(f"Not: özkaynağın {pct(sc['preferredShare'])} kadarı imtiyazlı hisselerindir; PD/DD ve ROE yalnızca adi hissedarların özkaynağıyla hesaplandı.")
        if num(sc.get('opEbitda')):
            lines.append(f"Not: tablodaki FAVÖK faaliyet dışı kazanç ve giderleri de içerir. FD/FAVÖK, net borç/FAVÖK, ROIC, kazanç getirisi ve faiz karşılama faaliyet kârıyla hesaplandı (faaliyet kârı + amortisman = {fmt(sc['opEbitda'])} milyon {f.get('currency') or 'USD'}).")
        if num(sc.get('fleetSales')):
            lines.append(f"Not: FCF getirisi ve marjı, düzenli olarak satılan araç ve makinelerin {fmt(sc['fleetSales'])} milyon {sc.get('currency') or 'USD'} gelirini de sayar; tablodaki serbest nakit akışı saymaz.")
        if num(sc.get('thinCapital')):
            lines.append(f"Not: ROIC boş; borç ve özkaynağın neredeyse tamamı nakit, kalan sermaye yalnızca {fmt(sc['thinCapital'])} milyon {sc.get('currency') or 'USD'}.")
        if num(sc.get('outsideCapital')):
            lines.append(f"Not: ROIC'teki sermaye, bağlı şirketlerdeki dış ortakların payını da içerir ({fmt(sc['outsideCapital'])} milyon {sc.get('currency') or 'USD'}).")
        if num(sc.get('otherClaims')):
            lines.append(f"Not: firma değeri, piyasa değeri ve net borca ek olarak imtiyazlı hisseleri ve bağlı şirketlerdeki dış ortakların payını da içerir ({fmt(sc['otherClaims'])} milyon USD).")
        newer = sc.get('newerQuarter') or {}
        if num(newer.get('ttmNetIncome')):
            lines.append(f"Not: şirket {newer['end']} çeyreğini açıkladı (net kâr {fmt(newer['netIncome'])} milyon USD); tablolarda henüz yok. F/K bu çeyreği içerir, diğer oranlar içermez.")
        elif newer:
            lines.append(f"Not: şirket {newer['end']} çeyreğini açıkladı ama rakamları tablolarda henüz yok; bütün oranlar bir önceki çeyreğe göredir.")
        one = sc.get('oneoff') or {}
        if num(one.get('normal')):
            lines.append(f"Not: F/K'daki kâr {fmt(one['profit'])} milyon USD; Yahoo'nun olağan dışı kalemler hariç kârı {fmt(one['normal'])} milyon USD"
                         + (f", bununla F/K {fmt(one['pe'])} olur." if num(one.get('pe')) else ' (zarar).'))
        if one.get('tax'):
            gain, before = one['tax']
            lines.append(f"Not: F/K'daki {fmt(one['profit'])} milyon USD kârın {'tamamı' if gain >= one['profit'] else 'bir bölümü'} vergi gelirinden gelir ({fmt(gain)} milyon USD)"
                         + (f' (vergi öncesi sonuç {fmt(before)} milyon USD)' if num(before) else '')
                         + '; her yıl tekrarlanması beklenmez, F/K olduğundan düşük görünür.')
        if one.get('equity'):
            lines.append(f"Not: F/K'daki {fmt(one['profit'])} milyon USD kârın içinde tek çeyrekte ({one['equity'][0]}) {fmt(abs(one['equity'][1]))} milyon USD iştirak {'zararı' if one['equity'][1] < 0 else 'kazancı'} var; tekrarlanmayabilir.")
        if num(sc.get('priorMcap')) or num(sc.get('listedMcap')):
            lines.append(f"Not: oranların payı {fmt(sc.get('priorMcap') or sc.get('listedMcap'), 0)} milyon USD'dir, tam piyasa değeri değil: "
                         + ('son bilançodan sonra çok hisse ihraç edildi, oranlar bilanço tarihindeki hisse sayısıyla hesaplandı.' if num(sc.get('priorMcap'))
                            else 'işin bir kısmı dış ortakların; F/K ve PD/DD yalnızca halka açık hisselerin değeriyle hesaplandı.'))
    if num(info.get('targetMeanPrice')):
        lines.append(f"Analist ortalama hedefi {fmt(info['targetMeanPrice'], 2)} USD ({given(info.get('numberOfAnalystOpinions'))} analist, öneri ortalaması {given(info.get('recommendationMean'))})")
    if fx:
        lines.append(f"Fama-French 5 faktör + momentum ({fx['n']} gün): yıllık alfa {pct(fx.get('alpha'))} (t={fx.get('alphaT')}), R²={fx.get('r2')}; "
                     + ', '.join(f"{k}={fx.get(k)} (t={fx.get(k + 'T')})" for k in ('Mkt-RF', 'SMB', 'HML', 'RMW', 'CMA', 'Mom')))
    lines += ['', 'Mali tablolar (milyon ' + cur + '):']
    blocks = [(f'Mali yıl sonu {p_}', f['annual'][p_]) for p_ in sorted(f['annual'], reverse=True)[:4]]
    against = common_profit.eps_against(f).get('annual', [])   # an EPS that contradicts its period's loss
    blocks = [(title, {**row, 'eps': None} if title[-10:] in against else row) for title, row in blocks]
    if f.get('ttm'):
        blocks.insert(0, (f"TTM, son çeyrek sonu {f['ttm']['end']}", {**f['ttm'], 'eps': None} if common_profit.ttm_eps_wrong(f) else f['ttm']))
    for title, row in blocks:
        parts = [f'{n}={fmt(row.get(k), 2 if k == "eps" else 1)}' for k, n in FIELDS if row.get(k) is not None]
        lines += ['', f'[{title}]', '; '.join(parts)]
    return '\n'.join(RULES + ['', '--- VERİ ---'] + lines)


PERIOD = re.compile(r'TTM|\d{4}(?:-\d\d-\d\d)?')


def plain_tags(answer):
    """The prompt's bracketed column tags in reader's words: "[Mali yıl sonu 2025-12-31]" -> "(mali yıl sonu 2025-12-31)", nothing
    where that period is the last one the line has named. A tag the model changed keeps its words. Until 2026-12-28 the tags were
    deleted, which left figures without their period."""
    def known(tag):
        if re.fullmatch(r'TTM(?:, son çeyrek sonu \d{4}-\d\d-\d\d)?', tag):
            return 'TTM'
        return 'mali' + tag[4:] if re.fullmatch(r'Mali yıl sonu \d{4}-\d\d-\d\d', tag) else None

    def short(m):
        exact = known(m[2])
        name, before = exact or m[2], answer[:m.start()].rsplit('\n', 1)[-1]
        if exact and PERIOD.findall(before[-60:])[-1:] == PERIOD.findall(exact)[:1]:
            return ''
        return m[1] + name[0].upper() + name[1:] if re.fullmatch(r'\s*(?:[-*]\s*)?', before) else f' ({name})'
    return re.sub(r'( ?)\[((?:TTM|Mali yıl sonu)[^\[\]\n]*)\]', short, answer)


DATE = re.compile(r'\b\d{1,2}\.\d{1,2}\.(?:19|20)\d\d\b')
NUMBER = re.compile(r'(?<![\d.,])(%\s?)?(\d{1,3}(?:[.,  \u202f]\d{3})+(?:[.,]\d+)?|\d+[.,]\d+|\d{4,})(?!\d)')


def amounts(text):
    """(as written, digits) of every figure of four digits or more; percentages and years are left out."""
    found = [(n, re.sub(r'\D', '', n).lstrip('0')) for percent, n in NUMBER.findall(DATE.sub(' ', text)) if not percent]
    return [(n, d) for n, d in found if len(d) >= 4 and not re.fullmatch(r'(19|20)\d\d', n)]


def strange_numbers(answer, text):
    """Figures of the answer that the prompt does not hold (the last digit may be rounded), and how many were compared.
    Texts written from the same day's data have 0 to 2 of 25 to 50; one is refused above max(2, a tenth)."""
    known = {d for _, d in amounts(text)}
    shown = {d: n for n, d in amounts(answer)}   # a figure said twice counts once
    return [n for d, n in shown.items() if not any(k.startswith(d[:-1]) for k in known)], len(shown)


def usable(answer, finish, text=''):
    """Reject short, cut-off or invented replies."""
    strange, compared = strange_numbers(answer, text) if text else ([], 0)
    return finish == 'stop' and len(answer) > 900 and 'Sırada' in answer and len(strange) <= max(2, compared // 10)


def thinking(model):
    """Off where the model lets us: "low" switched it on in the Nemotron models and they spent all 8,000 tokens on it
    (2026-12-23 to 27: 1 to 3 texts a night, the rest empty with finish "length")."""
    return {'effort': 'low', 'exclude': True} if model.startswith(('z-ai/', 'deepseek/')) else {'enabled': False}


def ask(key, model, text):
    body = {'model': model, 'temperature': 0.2, 'max_tokens': 8000, 'reasoning': thinking(model),
            'messages': [{'role': 'user', 'content': text}]}
    req = urllib.request.Request(API, json.dumps(body).encode(), {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=150) as resp:
        reply = json.load(resp)
    if reply.get('usage', {}).get('cost'):
        raise SystemExit('Ücretli yanıt döndü; durduruldu.')
    if not reply.get('choices'):
        err = reply.get('error') or {}
        raise ProviderError(err.get('code', '?'), str(err.get('message') or reply)[:200])
    choice = reply['choices'][0]
    return (choice['message'].get('content') or '').strip(), reply.get('model') or model, choice.get('finish_reason')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=40)
    ap.add_argument('--pause', type=float, default=4)
    ap.add_argument('--max-age', type=float, default=45, help='regenerate analyses older than this many days')
    ap.add_argument('--minutes', type=float, default=25,
                    help='no new symbol is started after this many minutes (2026-12-17: slow free models held the step '
                         'for 1 h 45 min until the job timeout cancelled the run, data and publish included)')
    ap.add_argument('--print', dest='show', help='print the prompt for one symbol and exit')
    args = ap.parse_args()
    uni = {m['symbol']: m for m in load('universe.json')['members']}
    fund = load('fundamentals.json')['companies']
    prices = load('prices.json')['companies']
    sc = (load('scorecard.json') or {}).get('companies', {})
    fx = (load('factors.json') or {}).get('companies', {})
    if args.show:
        s = args.show
        print(prompt(s, uni[s], fund[s], prices.get(s), sc.get(s), fx.get(s)))
        return
    key = os.environ.get('OPENROUTER_API_KEY', '').strip()
    if not key:
        sys.exit('OPENROUTER_API_KEY tanımlı değil.')
    done = json.loads(OUT.read_text()) if OUT.exists() else {}

    def stamp(s):
        f = fund[s]
        return [max(f['annual']) if f['annual'] else None, (f.get('ttm') or {}).get('end')]

    def older(s):   # its ratios have been corrected since
        return s in done and older_basis(sc.get(s), done[s]['generatedAt'])

    def stale(s):
        d = done.get(s)
        if not d:
            return True
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(d['generatedAt'])).days
        return d.get('periods') != stamp(s) or age > args.max_age or older(s)
    todo = sorted((s for s in fund if s in uni and fund[s].get('annual') and stale(s)),
                  key=lambda s: (s in done, not older(s), -((fund[s].get('info') or {}).get('marketCap') or 0)))
    made, start, gone = 0, time.monotonic(), set()   # gone: models the provider no longer serves in this run
    for s in todo:
        if made >= args.limit:
            break
        if time.monotonic() - start > args.minutes * 60:
            print(f'{args.minutes:g} dakikalık süre doldu; {made} analiz yazıldı, kalanlar sonraki çalışmada.', flush=True)
            break
        text, answer, used, finish = prompt(s, uni[s], fund[s], prices.get(s), sc.get(s), fx.get(s)), '', None, None
        if len(gone) == len(MODELS):
            print('Hiçbir ücretsiz model yanıt vermiyor (404); durduruldu.', flush=True)
            break
        for model in [m for m in MODELS if m not in gone]:
            try:
                answer, used, finish = ask(key, model, text)
            except urllib.error.HTTPError as e:
                detail = e.read().decode('utf-8', 'replace')[:160]
                print(f'{s} · {model} · HTTP {e.code} {detail}', flush=True)
                if e.code == 404:
                    gone.add(model)
                if e.code == 429 and 'free-models-per-day' in detail:
                    print('Günlük ücretsiz istek sınırı doldu.', flush=True)
                    return
                continue
            except ProviderError as e:
                print(f'{s} · {model} · sağlayıcı hatası {e.code}: {e.message}', flush=True)
                if str(e.code) == '404':
                    gone.add(model)
                if str(e.code) == '429' and 'per-day' in e.message:
                    print('Günlük ücretsiz istek sınırı doldu.', flush=True)
                    return
                continue
            except (OSError, ValueError, KeyError) as e:
                print(f'{s} · {model} · {type(e).__name__}: {str(e)[:160]}', flush=True)
                continue
            if usable(answer, finish, text):
                break
            print(f'{s} · {model} · reddedildi (bitiş: {finish}, {len(answer)} karakter, girdide olmayan sayı: {strange_numbers(answer, text)[0][:6]})', flush=True)
        if not usable(answer, finish, text):
            print(f'{s} · kullanılabilir yanıt yok, atlandı', flush=True)
            continue
        answer = plain_tags(answer)
        done[s] = {'text': answer, 'model': used, 'generatedAt': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'periods': stamp(s)}
        save(done)
        made += 1
        print(f'{made}/{args.limit} · {s} · {len(answer)} karakter · {used}', flush=True)
        time.sleep(args.pause)


if __name__ == '__main__':
    main()
