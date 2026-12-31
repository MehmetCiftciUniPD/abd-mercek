# ABD Mercek | S&P 500 araştırma

Statik GitHub Pages sitesi. Python betikleri (`research/`) ücretsiz kaynaklardan veri toplar,
`data/` altına JSON kesitleri yazar; `research/site.py` bunları `site/dist` içine yerleştirir ve
`research/publish-site.sh` `gh-pages` dalına gönderir. Sunucu yok.

- Python 3.12, `pip install -r requirements.txt`. Sözdizimi denetimi: `python -m py_compile research/*.py`.
- Testler: `python -m pytest -q tests` (çevrimdışı), `node tests/frontend/freshness.test.cjs` (sayfadaki kapanış denetimi) ve tarayıcı smoke testi `node tests/frontend/smoke.cjs`
  (`BASE_URL` ile sunulan `site/dist`, Playwright). Hepsi CI'da ve yayından önce çalışır.
- Yayın yalnızca `bash research/release.sh` ile yapılır. Önce `rollback/main-`, `rollback/pages-` ve `rollback/data-<damga>` dallarını
  iter, testleri çalıştırır, `main`'i ileri sarar (zorla push yok) ve yayımlar. `LOCAL_DATA=1`
  yerel `data/`'yı veri dalına yazar; veri dalı bu arada değiştiyse yazmaz. Geri almak için
  `bash research/rollback.sh <damga>` (`docs/ROLLBACK.md`).
- Yayın korumaları: `research/publish_guard.py`, şirket sayısı %10'dan ya da klasör başına dosya sayısı
  %20'den fazla düşmüş bir derlemeyi yayımlamaz; canlı site kalır. CI, derlemeden önce en son
  `main`'e ileri sarar.
- Betik sırası: `universe.py` → `prices.py` → `fundamentals.py` → `macro.py` → `factors.py` →
  `risk.py` → `smc.py` → `membership.py` → `backtest.py` → `pairs.py` → `earnings.py` → `options.py` → `providers.py` →
  `scorecard.py` → `ai-analyses.py` → `health.py` → `site.py`. `risk.py`, `backtest.py`, `pairs.py`
  ve `earnings.py` günlük kapanışları `.cache/close.pkl` dosyasından okur (`prices.py` yazar).
- Planlı çalışmalar: GitHub tetiklemeleri geç başlatıyor ya da düşürüyor; iki saatte bir ek tetikleme var ve hangi işin
  yapılacağını `research/run_plan.py` seçer (yuvası son çalışmadan beri geçen görev: `close` 22:17 hafta içi, `saturday`
  06:41 cumartesi). Görev yoksa çalışma durur; görev başlarken işaretlenir, böylece AI kotası tekrar harcanmaz.
- Çalışma sırasında yayın: `research/catch-up.sh` veri kaydından ve yayından önce son `main`'i alır; `research/*.py` değiştiyse indirme
  istemeyen hesapları (mali tabloların yeniden işlenmesi, risk, backtest, çiftler, bilanço tepkileri, skor, güven) yeni kodla yineler. İndirmeyen yeni bir hesap betiği bu listeye de eklenir.
- Smart money (SMC): `smc.py` indirme yapmaz; `prices.py`'nin `.cache/bars.pkl` dosyasındaki son bir yılın günlük mumlarını okur (yalnız bölünmeye göre düzeltilmiş) ve `smc.json` yazar.
  Kurallar BIST'in `research/smc.py` dosyasıyla aynıdır, birini değiştiren ötekini de değiştirir. Son seansın mumu olmayan ya da yıl içinde mumları eksik olan şirket okunmaz. Süzgeçler `site/static/smcfilters.js` içindedir; biri seçilince liste o olayın sütununu gösterir ve en yeniyle başlar (`event`);
  sayfadaki "belirgin fark ölçülmedi" cümlesi `smc-study.py` sonucudur. **Akıllı para** sekmesi (SEC bildirimleri) ayrı bir konudur.
- Seans içi çubuk: GitHub planlı çalışmaları saatlerce geç başlatır; `prices.py`, `factors.py` ve `membership.py`
  New York saatiyle hafta içi 16:30'dan önce bugünün günlük çubuğunu atar (`common.drop_unfinished`), seans süren gün kapanış sayılmaz.
- Fiyat denetimi: `prices.py` her indirmede `price_checks.py` ile tek günlük geri dönen sıçramayı (hissenin kendi oynaklığına göre aşırı ve hacmi normalin 5 katının
  altında olanı; çok yoğun hacimli gidip gelme gerçek haberdir), düzeltilmemiş
  bölünmeye benzeyen sıçramayı ve SPY hareket ederken donmuş kapanışları (bekleyen satın alma fiyatında hacimle işlem görenler hariç) işaretler (`price-anomalies.json`);
  işaretli hissenin serisi son işaretten sonra başlar ve `.cache/close.pkl` bu kırpılmış seriyi tutar. Doldurma yok.
  Yahoo bir hissenin geçmişinin yarısından fazlasını düşürürse (`prices.keep_history`) önceki çalışmanın serisi korunur; yeni kapanışlar
  yalnızca son ortak gün %1 içinde tutuyorsa eklenir, yoksa seri en çok 10 seans son bilinen kapanışta kalır (`prices.json` → `historyKept`).
  Karar ham indirme sayısıyla verilir; fiyat denetiminin kestiği seri geri getirilmez.
- Fiyatsız çubukta kapanış: Yahoo en yeni çubuğu hacimle ama fiyatsız verirse `prices.price_newest_bar` aynı günün resmî kapanışını
  Yahoo'nun chart yanıtındaki `regularMarketPrice` alanından okur (saati kapanıştan sonra olmalı). Yahoo fiyatsız çubukla temettüyü de
  vermediği için hak düşüm günü TradingView tarayıcısından okunur: o gün hak düşümü olan ve tarihi okunamayan hisse boş kalır, tarihler hiç
  okunamazsa hiçbir kapanış alınmaz. Kaç kapanışın böyle alındığı `prices.json` → `quoteCloses` içindedir. Tahmin yok.
  Günün en yüksek ve en düşüğü de aynı yanıttan alınır (`quote_bars` → `.cache/bars.pkl`), böylece `smc.py` son seansı okur; açılış yanıtta yoktur, boş kalır ve hiçbir hesap kullanmaz.
- Fiyatsız çubuk: bundan sonra da en yeni seans çubuğu üyelerin çoğu için fiyatsızsa ve o seansın kapanışından bu yana 13 saatten az geçtiyse
  `prices.py` hiçbir dosya yazmadan durur (`prices.fresh_unpriced`); görev geri alınır ve sonraki tetikleme yeniden dener. Daha eski fiyatsız çubuk yalnızca
  `health.py` uyarısıdır; doldurma yok.
  Seansın çubuğu hiç gelmediyse de aynı şekilde durur (`prices.missing_session`; NYSE tatilleri hem `prices.py` hem `page.html` içinde, her yıl uzatılır).
- Mali tablo sürümleri: `fundamentals.py` her dönemi `vintages.py` ile yalnızca eklenen bir depoya yazar
  (`statement-vintages.json`; düzeltmeler ve Yahoo'nun bıraktığı dönemler kalır, sürüm tarihi alındığı gündür).
  Depo bir önceki çalışmada varken bulunamazsa yeniden başlatılmaz, adım hata verir; `data-branch.sh push`
  veri dalında olan bir sürüm deposu yerelde yoksa dalı değiştirmez.
- Hisse sayısı ve bölünme: Yahoo bölünmeden sonra HBK'yi yeni ölçeğe çevirir, bilançodaki hisse sayısını (`sharesOut`) çoğu zaman
  çevirmez. İki dönemi karşılaştıran hesap `share_basis.py` kullanır; saklanan rakam değişmez, sayfada çevrilen değer ‡ ile gösterilir.
- Kısmi ortaklık (IBKR, BX, TKO, SPG gibi): Yahoo piyasa değeri dış ortakların paylarını da sayar, net kâr ve özkaynak saymaz. F/K ve PD/DD
  `listed_part.py` ile halka açık hisselerin değerinden hesaplanır (`listedMcap`); FD, F/S ve FCF getirisi tam piyasa değeriyle kalır.
- Bilançodan sonra ihraç (KMB, SWKS birleşmeleri): piyasa değeri yeni hisseleri sayar, eski bilanço saymaz. Bütün çarpanlar bilanço tarihindeki
  hisse sayısı × bugünkü fiyatla hesaplanır (`listed_part.before_issue`, `priorMcap`; `null` ise çarpan yok). `mcap` tam değerdir.
- Durdurulan faaliyetler: satılan işin kârı (KMB) net kârdadır; F/K `discontinued.py` ile sürdürülen kısımdan hesaplanır. Yalnızca Yahoo'nun açık
  satırı kullanılır, farktan türetilmez. Tablolardaki net kâr ve ROE değişmez; sayfa kalan işin ROE'sini notta yazar (`roeContinuing`).
- Satılan işin nakdi: Yahoo'nun işletme nakdi toplamı, yatırım harcaması yalnızca kalan işi kapsar. FCF getirisi ve FCF marjı `discontinued.free_cash` ile kalan işten hesaplanır
  (`discontinuedCash`), yalnızca dört çeyrek de ayrılmışsa (OXY'nin son çeyreği yılın tamamını gösterir; `soldCashInside`); yatırım harcaması boşken serbest nakit işletme nakdinden yüksekse (HON) oran boştur (`fcfUnclear`). Tablodaki rakam Yahoo'nundur.
- Müşteri parası: finans dışı sayılan ama kasasında müşterilerin parasını tutan şirkette (WSE, DLO) nakde ve nakit akışına dayanan oran hesaplanmaz (`client_money.py`, `clientMoney`).
  Yatırım harcaması boş gelen çeyrekte harcama hiç düşülmemişse ve olağan harcama büyükse (ENLT) FCF getirisi de boştur.
- İmtiyazlı hisse: piyasa değeri ve net kâr adi hissedarlarındır, bilançodaki özkaynak imtiyazlıları da içerir. PD/DD ve ROE `preferred.py` ile
  adi özkaynaktan hesaplanır; borç/özkaynak, ROIC ve tablolar toplam özkaynakla kalır.
- Yahoo'nun çelişen satırları: `common_profit.py` adi hisse temettüsü düşülmüş (ARES) ya da sıfırlanmış (CENX) net kârı düzeltir ve dönemi `commonFixed` ile işaretler (¶);
  zarar döneminde artı görünen HBK (DMRA, HON) saklanır ama gösterilmez ve hesaba girmez (§).
- Ana ortaklık özkaynağı: Yahoo'nun 0 verdiği dönemde (PAGP, XE) `parent_equity.py` toplam özkaynak − dış ortak payını yazar, dönemi `equityFixed` ile işaretler (#).
  Yahoo'nun iki dolu rakamı çelişiyorsa kendi satırı kalır.
- Atlanan çeyrek: Yahoo ~50 şirkette (AMZN, BAC, BA) aradaki bir çeyreği vermiyor. `missing_quarter.py` onu Yahoo'nun son 12 ay tablosundan diğer üç çeyreği çıkararak bulur;
  yalnızca nakit değişimi komşu çeyreklerin nakdiyle, net kâr da nakit akışının ilk satırıyla tutarsa (`derivedQuarter`, sayfada ◊; sürüm deposuna yazılmaz).
- Yıl sonu çeyreği: `year_quarter.py` yılın tamamını gösteren çeyreği (SNA, NTRS), bölünen şirketin karışık dört çeyreğini (HON, DD, APTV) ve giderleri çeyrekte başka sınıflanan şirketi (HLIT, VCTR) bulur; yıldan sonra satılan iş Yahoo'nun durdurulan faaliyet satırlarından da okunur (PPLI, ZD, TRS)
  (`yearQuarter`, sayfada ◆); etkilenen satırdan son 12 ay oranı kurulmaz, hasılat Yahoo'nun kendi piyasa değeri ÷ F/S oranından okunur. Rakamlar tabloda Yahoo'nundur.
- Birleşmede eski hisse sayısı: bilanço tarihinden önceki bir sayımı kullanan hesap `share_basis.before_merger` ile elenir (THRM). Son 12 aya sığan beşinci çeyrek temettüsü toplamaya girmez (`prices.paid_per_share`; FERG).
- Yarım işlenmiş bilanço: Yahoo'nun yeni çeyreğinde krediler "diğer yükümlülükler"e kayıp toplam borç yalnızca kiralamayı gösterirse (IART, ZBIO) borç boş bırakılır; bilanço eşitliğini
  bozan özkaynak ya da yükümlülük satırı diğer satırlardan hesaplanır (`balance_rows.py`, `sheetFixed`, sayfada ¤; `debtUnknown`).
- Açıklanmış ama tabloda olmayan çeyrek: Yahoo tabloları haftalarca geç dolduruyor (Aralık 2026'da 126 şirket; NVDA, WMT). `newer_quarter.py` F/K'yı Yahoo'nun son 12 ay net kârıyla
  hesaplatır, yalnızca bu kâr eksi üç çeyrek, yeni çeyreğin HBK × hisse sayısını tutuyorsa (`newerQuarter`); diğer oranlar eski çeyrekte kalır ve sayfa bunu yazar.
- Opsiyon: `options.py` yalnızca iki taraflı ve örtük oynaklığı en çok 5 puan (başabaşta 10) belirsiz bırakan kotasyonu kullanır (`usable`); put ile call oynaklığı başabaşta 10 puandan fazla ayrışıyorsa (vade içinde büyük temettü; PGR)
  eğim boştur; vade bilanço gününü kapsıyorsa `earnInside` yazılır.
- İki hisse sınıfı (GOOGL/GOOG, FOXA/FOX): Yahoo her sınıfa şirketin tüm değerini verir; harita ve sektör ortancası şirketi bir kez sayar (`share_classes.py`, `of`). Pay sayısı hem tablolardan hem öteki sınıftan %15'ten fazla ayrışan sınıfın
  değeri, tablolardaki pay sayısı × kendi fiyatıdır (FOXA).
- Alınıp yeniden satılan araç ve makineler (CAR, GM, DE): satış geliri dört çeyrekte de harcamanın %30'unu geçiyorsa FCF getirisi ve marjına eklenir (`resale.py`, `fleetSales`); tablodaki rakam Yahoo'nundur.
- Kazanç getirisi, firma değeri sahiplerin değerinin dörtte birinden azsa; ROIC, nakit düşülünce kalan sermaye borç + özkaynağın onda birinden azsa verilmez
  (`scorecard.MIN_EV_SHARE`, `MIN_CAPITAL_SHARE`).
- FVÖK ve FAVÖK: Yahoo'nun satırları yatırım kazancı ve değer düşüklüğünü de sayar (GOOGL, GIS). FD/FAVÖK, net borç/FAVÖK, ROIC, kazanç getirisi ve
  faiz karşılama `scorecard.operating_profit` ile faaliyet kârından hesaplanır; tablodaki FAVÖK Yahoo'nun satırıdır (`opEbitda` farkı bildirir). Yahoo'nun dört çeyrekte de dışarıda
  bıraktığı benzer gider (TRUP) `oneoff.recurring` ile faaliyet kârından düşülür.
- Yüzdelik sıralar: eşit değerler eşit sıra alır; her oran yalnızca aynı oranla sıralanır (`scorecard.pct_first`); kazanç getirisi olmayan (finans, MBLY gibi) net kâr / piyasa değeri sırasını, ROIC'i olmayan ROE sırasını alır. Zarar da sıraya girer.
- Banka, sigorta ve benzerleri (finans, brüt kârı yok; `lenderQuality`): kalite = ROE (herkes içinde), ROA (kendi aralarında), son 4 mali yılda ROE istikrarı; üçü de yoksa boş. Bileşikte değer ve kalite kendi aralarındaki sıradır.
- Altman Z: en yeni bilanço, oranlarla aynı esastaki hasılat ve faaliyet kârı, bugünkü piyasa değeri (`scorecard.altman`); son mali yılla bölge değişiyorsa `altmanYear` sayfada yazılır.
- Firma değeri: piyasa değeri + borç − nakit + imtiyazlı hisse + dış ortakların defter değeri. Up-C ve GYO'larda piyasa değerinin zaten saydığı
  birimler düşülür (`listed_part.outside_claim`; IBKR, BXP), çift sayılmaz. `otherClaims` eklenen tutarı bildirir.
- Dış ortaklar: faaliyet kârı ve serbest nakit akışı işin tamamınındır. ROIC'teki sermayeye payın tamamı (`listed_part.outside_capital`, `outsideCapital`), FCF getirisinin
  paydasına piyasa değerinin saymadığı kısmı (`outside_claim`) eklenir.
- Temettü getirisi son 12 ayda hisse başına ödenen temettü / fiyattır (`prices.paid_per_share` → `prices.json` `dps`); nakit akışı satırı değil: o satır imtiyazlı ve ortak
  paylarını sayar (OXY, MSTR), çeyrek atlar (GM, DIS), birleşmeden sonra eski hisse sayısına aittir (VMRK). `dps` 0 iken nakit ödenmişse getiri boştur (`payoutOther`); yıl içinde
  özel temettü varsa ya da temettü düşürülmüşse `divRegular` Yahoo'nun bugünkü oranıdır ve sayfada yazılır. `dps` yoksa eski yol: `pays_common`, `common_rate` (`payoutMixed`).
- 52 hafta zirve/dip işlem gören kapanışlardandır (`prices.price_range`); temettüye göre düzeltilmiş seri eski kapanışları aşağı çeker.
- Tek seferlik kalemler: `oneoff.py` yalnızca işaretler (Yahoo'nun "Normalized Income" satırı, tek çeyreğe yığılan iştirak kazancı ve kârın dörtte birini aşan vergi geliri; GOOGL, FIS, LYFT);
  F/K bildirilen kârla kalır, sayfa farkı yazar ve o şirkete "ucuz/pahalı" demez.
- İki evren: S&P 500 (varsayılan) ve Nasdaq (S&P 500 dışı, ≥ 1 milyar $, `nasdaq-universe.py`).
  Aynı betikler `MERCEK_UNIVERSE=nasdaq` ile Nasdaq için çalışır; o zaman evrene özgü dosyalar
  `nasdaq-` önekiyle okunur ve yazılır (`common.fname`). Opsiyon, backtest, çiftler, rejim ve yapay
  zekâ analizleri yalnızca S&P 500 içindir. Dolar dışı raporlayan şirketlerde değerleme oranı yoktur.
- SEC: `insiders.py` (Form 4 parayla alım/satımlar; SEC'in P ve S kodları özel satışı ve halka arzı borsa işleminden ayırmaz, sayfa "açık piyasa" demez) ve `institutions.py` (13F, tanınmış fonlar)
  `SEC_USER_AGENT` ortam değişkenini ister (GitHub depo secret'ı, loglarda maskelenir; ya da depo değişkeni). Bu değer iletişim e-postası
  içerir; hiçbir dosyaya, loga ya da commit'e yazma.
  Dipnotunda halka arzdan ya da özel satışla yapıldığı yazan alım `off` ile işaretlenir ve alım toplamlarına, toplu alıma girmez (`in_offering`, `offer90`; KYMR, KOD).
  Fiyatı hissenin kapanışına uymayan işlemde bildirimdeki kıymet adı ya da sonraki bölünme yazılır; imtiyazlı hisse, varant ve tahvil toplamlara girmez (`name_other_papers`, `other`; LI, FCNCA).
  Aynı satışı ayrı bildirimlerle veren fon, yöneticisi ve aile şirketi bir kez sayılır (`same_trade_once`; ROIV, STZ); fiyat alanına toplam tutar yazılmış bildirimde
  fiyat ve tutar boş kalır (`drop_totals_as_price`; SBLK).
  `insiders.py` okunmamış bildirim günlerini yeniden eskiye okur (95 gün; en çok 25 dakika, kalan sonraki çalışmada): `days` okunan günler, `from` bugüne kadar
  kesintisiz okunan ilk gün; 90 gün dolana kadar sayfa bu tarihi yazar. `institutions.py` pozisyonu CUSIP ile eşler (SEC'in teslim edilmeyen hisse dosyaları),
  çeyrek içindeki bölünmeyi alım saymaz, artık kendi raporunu vermeyen fonu (Scion, Pershing Square) listelemez (`notCurrent`).
- İzleme listesi ve uyarılar tamamen tarayıcıda (`localStorage`) çalışır; sunucuya veri gitmez.
- Backtest, her ay sonunda o gün S&P 500'de olan şirketlerle yapılır. Üyelik geçmişini `membership.py` kurar
  (Wikipedia değişiklik tablosunun son revizyonu; sembol değişikliği çıkış sayılmaz). Fiyatı olmayan eski üyeler
  sitede listelenir (üyelik döneminde ay sonu fiyatı olmayanlar dahil; çıkıştan sonra başlayan Yahoo serisi başka bir
  menkul kıymettir ve kullanılmaz); bugünkü üyelerle yapılan eski hesap karşılaştırma için durur.
- İşlem varsayımları `research/execution.py`: sinyal ay sonu kapanışıyla, işlem bir sonraki seansın kapanışında;
  maliyet düşük/temel/yüksek senaryo (alınan ya da satılan dolar başına %0,03 / %0,10 / %0,25, varsayım); kapasite karar
  günündeki 60 günlük işlem hacminden (`prices.py` → `.cache/dollar-volume.pkl`, `membership.py --prices` →
  `.cache/departed-dollar-volume.pkl`). Bugünkü likiditeyle geçmiş işlem yapılabilirliğine karar verme.
- Quant Lab (sitede **Lab** sekmesi): portföy optimizasyonu tarayıcıda `lab/returns.json` ile yapılır
  (Ledoit-Wolf kovaryans, izdüşümlü gradyan). Backtest yalnızca fiyata dayalı kurallar içerir ve
  hayatta kalanlar yanlılığı uyarısı sitede gösterilir; bu uyarıları kaldırma.
- `fundamentals.py --offline` önbellekten yeniden işler; `--limit N` en eski N kaydı yeniler.
  Boş Yahoo yanıtı hata sayılır ve önceki kaydı ezmez.
- Veri kontrolü: şirket dosyasındaki "k/7" `data_checks.py` sonucudur (`site.py` çağırır, veri yazmaz); 0–100 güven puanı gösterilmez. **Takvim** sekmesi `calendar.js` ile çalışır, BIST'teki dosyayla aynıdır;
  bilanço günü Yahoo'nun tahminidir, hak düşümü (`xd`) yalnızca açıklanmış gündür.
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
