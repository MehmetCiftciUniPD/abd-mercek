# ABD Mercek | S&P 500 araştırma

Statik GitHub Pages sitesi. Python betikleri (`research/`) ücretsiz kaynaklardan veri toplar,
`data/` altına JSON kesitleri yazar; `research/site.py` bunları `site/dist` içine yerleştirir ve
`research/publish-site.sh` `gh-pages` dalına gönderir. Sunucu yok.

- Python 3.12, `pip install -r requirements.txt`. Sözdizimi denetimi: `python -m py_compile research/*.py`.
- Betik sırası: `universe.py` → `prices.py` → `fundamentals.py` → `macro.py` → `factors.py` →
  `risk.py` → `backtest.py` → `pairs.py` → `earnings.py` → `options.py` → `providers.py` →
  `scorecard.py` → `ai-analyses.py` → `health.py` → `site.py`. `risk.py`, `backtest.py`, `pairs.py`
  ve `earnings.py` günlük kapanışları `.cache/close.pkl` dosyasından okur (`prices.py` yazar).
- İki evren: S&P 500 (varsayılan) ve Nasdaq (S&P 500 dışı, ≥ 1 milyar $, `nasdaq-universe.py`).
  Aynı betikler `MERCEK_UNIVERSE=nasdaq` ile Nasdaq için çalışır; o zaman evrene özgü dosyalar
  `nasdaq-` önekiyle okunur ve yazılır (`common.fname`). Opsiyon, backtest, çiftler, rejim ve yapay
  zekâ analizleri yalnızca S&P 500 içindir. Dolar dışı raporlayan şirketlerde değerleme oranı yoktur.
- SEC: `insiders.py` (Form 4 açık piyasa alım/satımları) ve `institutions.py` (13F, tanınmış fonlar)
  `SEC_USER_AGENT` ortam değişkenini ister (GitHub depo değişkeni). Bu değer iletişim e-postası
  içerir; hiçbir dosyaya, loga ya da commit'e yazma.
- İzleme listesi ve uyarılar tamamen tarayıcıda (`localStorage`) çalışır; sunucuya veri gitmez.
- Quant Lab (sitede **Lab** sekmesi): portföy optimizasyonu tarayıcıda `lab/returns.json` ile yapılır
  (Ledoit-Wolf kovaryans, izdüşümlü gradyan). Backtest yalnızca fiyata dayalı kurallar içerir ve
  hayatta kalanlar yanlılığı uyarısı sitede gösterilir; bu uyarıları kaldırma.
- `fundamentals.py --offline` önbellekten yeniden işler; `--limit N` en eski N kaydı yeniler.
  Boş Yahoo yanıtı hata sayılır ve önceki kaydı ezmez.
- Eksik değerler `null` kalır. Eksik girdiden oran veya skor üretme. Finans sektöründe ROIC,
  Altman Z, Greenblatt ve net borç/FAVÖK hesaplanmaz.
- Tutarlar milyon, raporlama para birimi (`currency`); hisse başı değerler birim. TTM yalnızca dört
  ardışık çeyrek varsa hesaplanır.
- Anahtarlar yalnızca ortam değişkeninden okunur (GitHub secrets). Hiçbir dosyaya yazma.
- `site/page.html` tek dosya: stil + betik. Dış metinleri `textContent` ile ekle. İlk yük
  `data.json`; şirket ayrıntısı `co/<SEMBOL>.json`.
- `.cache/`, `site/dist/` ve `data/` main dalına commit edilmez. Veri kesitleri `data` dalında
  geçmişsiz tek commit olarak durur: `bash research/data-branch.sh pull` ile `data/` klasörüne
  indirilir, iş akışı `push` ile günceller. Yerelde betik çalıştırmadan önce `pull` yapın.
- Claude Code ajanları `.claude/agents/` altında: `veri-toplayici`, `dogrulayici`,
  `donem-guncelleyici`, `kaynak-uzlastirici`, `temel-analiz-karti`, `arayuz-gelistirici`,
  `kod-temizleyici`, `ozetleyici`, `quant-arastirmaci` ve genel analist ajanları `earnings-analyst`,
  `financial-statement-analyst`, `macro-economist`, `sector-analyst`, `valuation-expert`.
- Yayından önce `dogrulayici` ajanını çalıştır.
