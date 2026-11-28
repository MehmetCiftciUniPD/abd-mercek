# ABD Mercek

S&P 500 şirketleri için statik bir araştırma sitesi: fiyat ve getiri, dört yıllık mali tablolar,
temel analiz skor kartı (Piotroski F, Altman Z, Greenblatt, değer/kalite/momentum yüzdelikleri),
Fama-French 5 faktör + momentum maruziyeti, FRED makro göstergeleri ve yapay zekâ ile üretilmiş
şirket analizleri. [bist-mercek](https://github.com/MehmetCiftciUniPD/bist-mercek) projesinin ABD
sürümüdür; aynı düzeni (Python toplayıcılar → `data/` → GitHub Pages) ve aynı ajanları kullanır.

## Sekmeler

Harita (S&P 500 ısı haritası) · İzleme (kendi listeniz ve uyarılar) · Nasdaq (S&P 500 dışı,
≥ 1 milyar $) · Keşfet · Lab · Akıllı para (SEC içeriden alımlar ve 13F) · Liste · Makro ·
Faktörler · Veri.

## SEC verisi için bir kez yapılacak ayar

İçeriden alımlar ve büyük fon (13F) verisi SEC EDGAR'dan gelir. SEC, otomatik isteklerde iletişim
e-postası ister. **Settings → Secrets and variables → Actions → Variables → New repository
variable**: ad `SEC_USER_AGENT`, değer `ABD Mercek adiniz@ornek.com` biçiminde. Değer koda
yazılmaz; iş akışı yalnızca SEC'e gönderir. Tanımlı değilse bu iki bölüm boş kalır, gerisi çalışır.

## Quant Lab

Sitenin **Lab** sekmesi altı araç içerir:

| Araç | Ne yapar | Betik |
|---|---|---|
| Portföy | Seçilen hisseler için eşit ağırlık, en düşük varyans, en yüksek Sharpe ve risk paritesi; etkin sınır, korelasyon ısı haritası, geçmiş getiri. Hesap tarayıcıda yapılır. | `risk.py` (haftalık getiriler) |
| Backtest | Momentum, düşük oynaklık, kısa vadeli dönüş, eşit ağırlık ve trend takibi stratejilerinin aylık yeniden dengelemeli testi | `backtest.py` |
| Opsiyonlar | En büyük 100 şirkette örtük oynaklık, IV/gerçekleşen oranı, eğim, put/call oranı, bilanço için fiyatlanan hareket | `options.py` |
| Bilanço etkisi | HBK sürprizi, açıklama günü tepkisi ve 20 günlük kayma (PEAD), yaklaşan bilanço takvimi | `earnings.py` |
| Rejim ve risk | Getiri eğrisiyle resesyon olasılığı, piyasa genişliği, trend, VIX ve kredi farkı; VaR/CVaR ve düşüşler | `risk.py` |
| Çiftler | Aynı alt sektörde Engle-Granger eşbütünleşme taraması, yarı ömür ve güncel z-skoru | `pairs.py` |

## Veri kaynakları

Quant Science'ın "ücretsiz piyasa verisi için Python kütüphaneleri" listesindeki kaynakların bu projedeki yeri:

| Kütüphane / API | Anahtar | Kullanım |
|---|---|---|
| **yfinance** | gerekmez | Fiyatlar, mali tablolar, değerleme, analist notları, bilanço tarihleri (`prices.py`, `fundamentals.py`) |
| **pandas-datareader** | gerekmez | FRED makro serileri (`macro.py`), Fama-French faktörleri (`factors.py`) |
| Polygon.io / Massive | `POLYGON_API_KEY` | İkinci kaynak kapanış (tüm ABD hisseleri tek çağrıda), Yahoo kontrolü |
| Alpaca-py (REST) | `ALPACA_API_KEY_ID`, `ALPACA_API_SECRET_KEY` | İkinci kaynak kapanış (IEX), Yahoo kontrolü |
| Tiingo | `TIINGO_API_KEY` | En büyük 20 şirkette ikinci kaynak kapanış |
| Twelve Data | `TWELVEDATA_API_KEY` | En büyük 16 şirkette ikinci kaynak kapanış |
| marketstack | `MARKETSTACK_API_KEY` | En büyük 60 şirkette ikinci kaynak kapanış (tek çağrı) |
| Alpha Vantage | `ALPHAVANTAGE_API_KEY` | Piyasa haber duyarlılığı + 10 şirkette kapanış |
| Finnhub | `FINNHUB_API_KEY` | En büyük 60 şirketin haberleri ve analist öneri dağılımı |
| Nasdaq Data Link (Quandl) | `NASDAQ_DATA_LINK_API_KEY` + değişken `NASDAQ_DATASETS` | Seçilen veri setlerinin son değeri |
| IBApi (Interactive Brokers) | TWS/Gateway oturumu | Kullanılmıyor: GitHub Actions'ta açık bir aracı kurum oturumu çalıştırılamaz |
| Tradier | aracı kurum hesabı | Kullanılmıyor: hesap gerektirir |

Anahtarlı kaynakların hepsi isteğe bağlıdır; hiçbiri tanımlı değilse site yalnızca yfinance ve
pandas-datareader ile eksiksiz çalışır. Anahtarlar depo ayarlarında **Settings → Secrets and
variables → Actions** altına eklenir; kodda veya veride yer almaz.

## Kurulum (GitHub Pages)

1. Bu depoyu GitHub'a gönderin (`main` dalı).
2. **Settings → Pages → Build and deployment**: *Deploy from a branch*, dal `gh-pages`, klasör `/ (root)`.
3. **Settings → Actions → General → Workflow permissions**: *Read and write permissions*.
4. İsteğe bağlı: `OPENROUTER_API_KEY` (ücretsiz modellerle yapay zekâ analizi) ve yukarıdaki anahtarlar.
5. **Actions → Günlük veri ve site yayını → Run workflow** ile ilk yayını başlatın.

İş akışı hafta içi New York kapanışından sonra (22:17 UTC) ve cumartesi sabahı çalışır: fiyatları,
makro ve faktör verisini yeniler; mali tabloları en eski kayıttan başlayarak her gün 120, cumartesi
400 şirket yeniler; skor kartını hesaplar, veri sağlığını denetler (sorun varsa "Veri sağlığı"
başlıklı bir issue açar), `data/` değişikliklerini commit eder ve siteyi `gh-pages` dalına yayınlar.

## Yerelde çalıştırma

Veriler `main` dalında değil, geçmişsiz tutulan `data` dalındadır (günlük yenileme depoyu
büyütmesin diye). Önce son kesiti indirin:

```bash
bash research/data-branch.sh pull
pip install -r requirements.txt
cd research
python universe.py && python prices.py && python fundamentals.py && python macro.py && python factors.py
python risk.py && python backtest.py && python pairs.py && python earnings.py && python options.py
python providers.py && python scorecard.py && python health.py && python site.py
# Nasdaq listesi
python nasdaq-universe.py
MERCEK_UNIVERSE=nasdaq python prices.py   # aynı şekilde fundamentals, factors, risk, earnings, scorecard
cd ../site/dist && python3 -m http.server 8000
```

`fundamentals.py` ilk seferde ~15 dakika sürer; Yahoo "Invalid Crumb" veya 429 döndürürse
`--workers 1` ile tekrar çalıştırın, önbellek (`.cache/`) kaldığı yerden devam eder.

Yöntem ayrıntıları: [`research/README.md`](research/README.md). Ajanlar: [`AGENTS.md`](AGENTS.md).

Bu site yatırım tavsiyesi değildir.
