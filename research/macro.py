"""US macro indicators from FRED through pandas-datareader (no key).

Writes data/macro.json: for each series the latest value and date, the value
one month and one year earlier, and a weekly (or native, if lower) history of
up to ten years for the charts. Transformations are explicit in `transform`:
'yoy' is the 12-month percentage change of an index, 'diff' the monthly change.
"""
import datetime as dt

import pandas as pd
import pandas_datareader.data as web

from common import clean, now_iso, save, envelope, weekly

SERIES = [
    # (id, label, unit, transform, group)
    ('DFF', 'Fed politika faizi (efektif)', '%', None, 'Faiz'),
    ('DGS3MO', '3 ay hazine faizi', '%', None, 'Faiz'),
    ('DGS2', '2 yıl hazine faizi', '%', None, 'Faiz'),
    ('DGS10', '10 yıl hazine faizi', '%', None, 'Faiz'),
    ('T10Y2Y', '10 yıl - 2 yıl farkı', 'puan', None, 'Faiz'),
    ('T10Y3M', '10 yıl - 3 ay farkı', 'puan', None, 'Faiz'),
    ('T10YIE', '10 yıl başabaş enflasyon', '%', None, 'Enflasyon'),
    ('MORTGAGE30US', '30 yıl konut kredisi faizi', '%', None, 'Faiz'),
    ('CPIAUCSL', 'TÜFE (yıllık)', '%', 'yoy', 'Enflasyon'),
    ('CPILFESL', 'Çekirdek TÜFE (yıllık)', '%', 'yoy', 'Enflasyon'),
    ('PCEPILFE', 'Çekirdek PCE (yıllık)', '%', 'yoy', 'Enflasyon'),
    ('UNRATE', 'İşsizlik oranı', '%', None, 'İstihdam'),
    ('PAYEMS', 'Tarım dışı istihdam (aylık değişim)', 'bin kişi', 'diff', 'İstihdam'),
    ('ICSA', 'İlk işsizlik başvuruları', 'kişi', None, 'İstihdam'),
    ('SAHMREALTIME', 'Sahm resesyon göstergesi', 'puan', None, 'İstihdam'),
    ('A191RL1Q225SBEA', 'Reel GSYH büyümesi (çeyreklik, yıllıklandırılmış)', '%', None, 'Büyüme'),
    ('INDPRO', 'Sanayi üretimi (yıllık)', '%', 'yoy', 'Büyüme'),
    ('RSAFS', 'Perakende satışlar (yıllık)', '%', 'yoy', 'Büyüme'),
    ('UMCSENT', 'Michigan tüketici güveni', 'endeks', None, 'Büyüme'),
    ('VIXCLS', 'VIX oynaklık endeksi', 'endeks', None, 'Risk'),
    ('BAMLH0A0HYM2', 'Yüksek getirili tahvil farkı', '%', None, 'Risk'),
    ('BAMLC0A0CM', 'Yatırım yapılabilir tahvil farkı', '%', None, 'Risk'),
    ('NFCI', 'Chicago Fed finansal koşullar', 'endeks', None, 'Risk'),
    ('DTWEXBGS', 'Dolar endeksi (geniş)', 'endeks', None, 'Piyasa'),
    ('DCOILWTICO', 'WTI ham petrol', '$/varil', None, 'Piyasa'),
    ('WALCL', 'Fed bilanço büyüklüğü', 'milyon $', None, 'Likidite'),
    ('M2SL', 'M2 para arzı (yıllık)', '%', 'yoy', 'Likidite'),
]


def at(s, day):
    past = s[s.index <= day]
    return clean(past.iloc[-1], 3) if len(past) else None


def change(raw, months, percent):
    """Change over `months` calendar months. A month FRED leaves empty (October 2025, no price survey) stays empty: dropped
    first, the twelfth row back was thirteen months back and a year ago's inflation read 2.99% instead of 2.70%."""
    s = raw.dropna().asfreq('MS')
    out = (s / s.shift(months) - 1) * 100 if percent else s - s.shift(months)
    return out.dropna()


def before(s, last):
    """(previous observation period's value, its step). A monthly series compares with the calendar month before it, a
    quarterly one with the quarter before it; empty when FRED has none (October 2026 inflation: its year-ago month was never
    surveyed), never the one before that. Daily and weekly series compare with the last value a month earlier."""
    gap = pd.Series(s.index).diff().dt.days.median()
    if gap >= 27:
        step = 3 if gap > 80 else 1
        v = s.get(last - pd.DateOffset(months=step))
        return clean(v, 3), 'Q' if step == 3 else 'M'
    return at(s, last - pd.DateOffset(months=1)), None


def main():
    start = dt.date.today() - dt.timedelta(days=365 * 11)
    out, gaps = {}, []
    for sid, label, unit, tr, group in SERIES:
        try:
            raw = web.DataReader(sid, 'fred', start)[sid]
            s = raw.dropna()
        except Exception as e:
            gaps.append({'id': sid, 'reason': str(e)[:160]})
            continue
        if tr == 'yoy':
            s = change(raw, 12, True)
        elif tr == 'diff':
            s = change(raw, 1, False)
        if s.empty:
            gaps.append({'id': sid, 'reason': 'boş seri'})
            continue
        last = s.index[-1]
        span = (s.index[-1] - s.index[0]).days / max(len(s) - 1, 1)
        h = s[s.index >= last - pd.Timedelta(days=365 * 10)]
        if span < 5:  # daily data: sample weekly for the chart
            h = weekly(h)[0].dropna()   # an unfinished week keeps its last observation's date
        m1, step = before(s, last)
        out[sid] = {'label': label, 'unit': unit, 'group': group, 'transform': tr,
                    'date': last.date().isoformat(), 'value': clean(s.iloc[-1], 3),
                    'm1': m1, 'step': step, 'y1': at(s, last - pd.DateOffset(years=1)) if step is None else clean(s.get(last - pd.DateOffset(years=1)), 3),
                    'url': f'https://fred.stlouisfed.org/series/{sid}',
                    'h': {'d': [d.date().isoformat() for d in h.index], 'v': [clean(v, 3) for v in h.values]}}
    save('macro.json', {**envelope(as_of=max((v['date'] for v in out.values()), default=now_iso()[:10]), sources=['FRED (St. Louis Fed)'],
                                   coverage={'series': len(out), 'gaps': len(gaps)}, methodology='macro@2', shared=True,
                                   limitations=['Revize edilmiş son değerler (vintage değil); seriler farklı sıklıkta ve gecikmeyle yayımlanır.']),
                        'source': 'FRED (St. Louis Fed) / pandas-datareader', 'retrieved': now_iso(), 'series': out, 'gaps': gaps})
    print(f'{len(out)} series, {len(gaps)} gaps')


if __name__ == '__main__':
    main()
