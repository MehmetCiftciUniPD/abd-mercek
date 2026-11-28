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

## Risk ve rejim (`risk.py`)

VaR ve CVaR %95, son 252 günlük getirilerle tarihsel simülasyondur. Kayan beta 63 işlem günlük
pencereyle SPY'a göre hesaplanır. Resesyon olasılığı New York Fed'in getiri eğrisi modelidir:
P = Φ(−0,5333 − 0,6330 × aylık ortalama 10 yıl − 3 ay farkı). Rejim etiketi altı göstergenin
(+1 / 0 / −1) toplamıdır; eşikler `regime.json` içinde metin olarak yazılıdır. FRED, ICE BofA kredi
farkı serilerini son üç yılla sınırladığından o yüzdelik üç yıla göredir.

## Backtest (`backtest.py`)

Ay sonu kapanışlarla kurulan, bir sonraki ay tutulan eşit ağırlıklı 50 hisselik sepetler. Momentum:
t−12'den t−1'e getiri; düşük oynaklık: 252 günlük günlük oynaklık; dönüş: son ay getirisi. Maliyet
tek yönlü devir başına 10 baz puan. Nakit 3 aylık hazine bonosu getirir. Evren bugünkü üyelerdir
(hayatta kalanlar yanlılığı); temel veriye dayalı skorlar geçmişe dönük olmadığından test edilmez.

## Opsiyonlar (`options.py`)

~30 günlük vadede başabaş call ve put IV ortalaması; eğim %90 put IV − %110 call IV; beklenen
bilanço hareketi, yalnızca açıklama 21 gün içindeyse, açıklamadan sonraki ilk vadede başabaş
straddle orta fiyatı / spot (o vadeye kadarki olağan dalgalanmayı da içerir). Kullanım fiyatı
hedefe %4'ten uzak düşerse ölçü boş kalır. Alış-satış
fiyatı olmayan veya IV'si %1'in altındaki kullanım fiyatları atlanır.

## Bilançolar (`earnings.py`)

Saat 12:00'den (New York) önceki açıklamalar aynı gün, sonrakiler ertesi işlem günü fiyatlanır.
Kayma, tepki gününün kapanışından itibaren ölçülür ve SPY'a göre farktır. Havuz istatistikleri
tüm şirketlerin son sekiz çeyreğinin sürpriz büyüklüğüne göre beşe bölünmesiyle hesaplanır.

## Çiftler (`pairs.py`)

Aynı GICS alt sektöründeki her çift için 504 günlük log fiyatlar, en küçük kareler hedge oranı ve
bir gecikmeli ADF; t < −3,37 (%5, iki değişken). Getiri korelasyonu ≥ 0,5 ve yarı ömür 2-120 gün
şartı vardır. Çoklu test nedeniyle bazı çiftler tesadüfen geçer.

## Nasdaq listesi (`nasdaq-universe.py`)

Nasdaq Trader sembol dizini (menkul türü, test ihracı, ETF, listeleme durumu) ve nasdaq.com
tarayıcısı (piyasa değeri, sektör). Şirket hissesi ve ADR olup varant, unit, hak, imtiyazlı hisse,
tahvil olmayan, listeleme durumu normal, S&P 500'de olmayan ve piyasa değeri ≥ 1 milyar $
şirketler. Nasdaq'ın sektör adları GICS adlarına yaklaşık eşlenir. Mali tablolar günde en eski
150 kayıttan yenilenir; skorlar yalnızca Nasdaq listesi içinde sıralanır.

## SEC (`insiders.py`, `institutions.py`)

Form 4: EDGAR günlük form dizinlerinden izlenen şirketlerin bildirimleri; yalnızca açık piyasa
alımı (P) ve satışı (S). 10b5-1 planlı satışlar işaretlenir; 90 günlük toplamlar ve 30 günde en az
iki yöneticinin alımı ("toplu alım") hesaplanır. 13F: tanınmış fonların son iki 13F-HR raporu
CUSIP bazında karşılaştırılır (yeni, artırdı, azalttı, çıkış); hisseler ada göre eşleştirilir,
eşleşmeyenler adıyla kalır. Her iki betik `SEC_USER_AGENT` ister; saniyede ~7 istekle sınırlıdır.

## Sağlık ve ikinci kaynaklar

`health.py` kapsamı, tazeliği, boş Yahoo yanıtlarını ve (anahtar varsa) aynı tarihli ikinci kaynak
kapanışlarıyla Yahoo arasındaki %1'den büyük farkları denetler.
