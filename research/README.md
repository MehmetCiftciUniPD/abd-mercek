# Yöntem

## Kaynaklar ve dosyalar

| Betik | Kaynak | Çıktı |
|---|---|---|
| `universe.py` | Wikipedia "List of S&P 500 companies" | `universe.json` |
| `prices.py` | Yahoo Finance (yfinance), düzeltilmiş günlük kapanış, 6 yıl | `prices.json`, `price-history.json` (haftalık, 5 yıl) |
| `fundamentals.py` | Yahoo Finance (yfinance) | `fundamentals.json` |
| `macro.py` | FRED (pandas-datareader) | `macro.json` |
| `factors.py` | Kenneth R. French Data Library (pandas-datareader) | `factors.json` |
| `providers.py` | İsteğe bağlı anahtarlı API'ler | `extras.json` |
| `scorecard.py` | yukarıdakiler | `scorecard.json` |
| `ai-analyses.py` | OpenRouter ücretsiz modelleri | `ai-analyses.json` |
| `health.py` | yukarıdakiler | `health.json` |

## Fiyat ölçüleri

Kapanışlar temettü ve bölünmeye göre düzeltilmiştir; getiriler toplam getiridir. Oynaklık son bir
yılın günlük getirilerinin yıllıklandırılmış standart sapmasıdır; beta SPY'a karşı bir yıllık
günlük regresyondur. Sektöre göre getiri ilgili SPDR sektör ETF'ine göredir.

## Mali tablolar

Yahoo'nun yıllık ve çeyreklik gelir tablosu, bilanço ve nakit akışı satırları sabit etiketlerle
okunur (`ROWS`). TTM son dört çeyreğin toplamıdır; dört çeyrek 300 günden kısa bir aralıkta değilse
hesaplanmaz. Bilanço kalemleri TTM'de son çeyrekten alınır. FCF Yahoo vermezse işletme nakit akışı
+ yatırım harcaması olarak hesaplanır.

## Skor kartı

- Akımlar TTM, yoksa son mali yıl (`basis`). Piyasa değeri Yahoo `marketCap`.
- **Piotroski F**: son iki mali yıl; dokuz sinyalden biri eksikse skor yok (`fParts`).
- **Altman Z** (1968, orijinal): finans, gayrimenkul ve kamu hizmetleri hariç.
- **ROIC**: FVÖK × (1 − efektif vergi, %0-35 arası) / (borç + özkaynak − nakit).
- **Greenblatt**: finans dışı, FVÖK/FD > 0 olan şirketlerde FVÖK/FD ve ROIC sıralarının toplamı.
- **Yüzdelikler** (S&P 500 içinde 0-100): değer (FVÖK/FD veya kazanç getirisi, FCF getirisi,
  defter/piyasa), kalite (ROIC veya ROE, brüt marj, F-Skor, düşük tahakkuk), momentum (12-1 ay),
  düşük oynaklık. Bileşik skor dördü de varsa ortalamadır.
- Sektör medyanları en az beş değer varsa hesaplanır.

## Faktörler

Günlük Fama-French 5 faktör (2x3) ve momentum; French kütüphanesinin son tarihine kadar 756 işlem
günü. Her hissenin risksiz faiz üstü getirisi altı faktöre en küçük kareler ile regres edilir;
alfa yıllıklandırılır (×252). En az 250 gözlem gerekir. Kütüphane 1-2 ay gecikmeli yayınlanır.

## Makro

FRED serileri son 11 yıl alınır; günlük seriler grafik için haftalığa indirgenir. `yoy` dönüşümü
endeksin 12 aylık yüzde değişimidir, `diff` aylık farktır.

## Sağlık ve ikinci kaynaklar

`health.py` kapsamı, tazeliği, boş Yahoo yanıtlarını ve (anahtar varsa) aynı tarihli ikinci kaynak
kapanışlarıyla Yahoo arasındaki %1'den büyük farkları denetler.
