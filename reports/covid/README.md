# COVID deneyi, 1. aşama

> **Test sonrası, keşif amaçlı.** Model `model-v1` olarak dondurulmuştur; bu deneyde hiçbir şey yeniden eğitilmedi ya da
> ayarlanmadı. 2010–2012 test sonuçları aynen geçerlidir. Buradaki sayılar teslim edilen modelin performans iddiası değildir.

**Soru:** 2008 krizinden öğrenen model, hiç görmediği COVID döneminde ne tahmin etti? Bir izleme sistemi bunu kaçıncı ayda
fark ederdi? "90+ gün gecikme = batma" tanımı kriz anında anlamını yitirdi mi?

## Kısa cevap

Asıl grup: 2013–2019 kuşakları, Şubat 2020'de açık 476.528 kredi (%5 örneklem).

1. **"90+ gün = batma" COVID'de başka bir şeyi ölçtü.** 12 ayda kredilerin %4,19'u ham tanımla battı. Bunların **%91,4'ü** 90+
   olduğu ay ertelemedeydi. 90+ olanların 18 ay sonra %0,2'sinden azı zararla kapanmıştı; COVID öncesinde aynı kuşaklarda %5,9,
   2008–2010'da %26,3. Dönemin icra yasakları da bu farkta pay sahibi olabilir.
2. **Model ham batmayı çok az tahmin etti** (12 ayda tahmin/gerçek 0,24). Erteleme ayıklanınca aynı ölçüde kaldı (1,10), ama
   24 ayda yine altında (0,76). Bu ikinci sonuç arındırma kuralına duyarlıdır.
3. **Sıralama zayıfladı.** Batma AUC'si COVID öncesi 24 ayda 0,824, COVID'in 24 ayında 0,781; ay içi sıralamada 0,826'dan 0,734'e.
4. **İzleme ikinci ayda net uyarırdı.** Skorun PSI'si Mart 2020'de 0,10'a ancak ulaştı (0,101), Nisan'da 1,64'e çıktı.
   Etiketteki patlama ise Haziran'da (4. ay) görüldü.

## Ham batmaların ne kadarı ertelemeden geliyor?

Kredinin ham tanımla battığı aydaki durumu. F = erteleme planı (alan 102), C = COVID ödeme ertelemesi (alan 106).

| Grup, ufuk | Ham batma | F ya da C | İkisi de değil | F/C payı | Portföye oranla: toplam = F/C + diğer |
|---|---|---|---|---|---|
| 2013–2019, 12 ay | 19.966 | 18.239 | 1.727 | **%91,4** | %4,19 = 3,83 + 0,36 |
| 2013–2019, 24 ay | 21.958 | 19.652 | 2.306 | **%89,5** | %4,61 = 4,12 + 0,48 |
| 2005–2012, 12 ay | 3.126 | 2.682 | 444 | **%85,8** | %2,41 = 2,06 + 0,34 |
| 2005–2012, 24 ay | 3.521 | 2.878 | 643 | **%81,7** | %2,71 = 2,21 + 0,49 |

Neredeyse hepsi F'dir: C, gecikmeyi sıfırlayarak başlar. İki durum, küçük hücre kuralı gereği ayrı verilmedi. Yuvarlama
yüzünden toplamlar 0,01 oynayabilir.

![Ham batmaların erteleme durumu](default_status_at_event.png)

**90+ olduktan 18 ay sonra** (yüzde; "güncel" = gecikmesi yok; kredi sayısı 100'e yuvarlı):

| Dönem, kuşak | Kredi | Güncel | Erken kapandı | Hâlâ 90+ | Zararla kapandı |
|---|---|---|---|---|---|
| COVID, 2013–2019 | 18.900 | 51,8 | 33,9 | 11,1 | < 0,2 (gizli) |
| COVID, 2005–2012 | 2.900 | 56,8 | 29,4 | 10,4 | < 1,0 (gizli) |
| COVID öncesi, 2013–2019 | 2.500 | 55,0 | 17,0 | 11,0 | 5,9 |
| COVID öncesi, 2005–2012 | 1.500 | 45,1 | 19,3 | 12,2 | 11,0 |
| 2008 krizi, 2005–2012 | 21.000 | 31,7 | 3,1 | 29,9 | 26,3 |

- "Gizli": 30'dan az kredi. Yazılan üst sınır 29 kredinin payıdır; gerçek sayı daha düşük olabilir.
- 90+ sonrası düzelme COVID'e özgü değil: COVID öncesinde de benzer oranda kredi güncele dönüyordu. Değişen, zararla
  kapanışın neredeyse yok olması ve erken kapanışın artması.
- COVID'de icra yasakları da vardı. Düşük zarar oranı yalnız borçlunun iyileşmesiyle açıklanamaz.

## Seviye: tahmin ve gerçekleşen

Birikimli yüzde; "oran" = gerçek makrolu tahmin / gerçekleşen.

| Grup | Ufuk | Model, gerçek makro | Model, sabit makro | Ham | Oran | Arındırılmış | Oran |
|---|---|---|---|---|---|---|---|
| 2013–2019 | 12 ay | 0,99 | 0,34 | 4,19 | **0,24** | 0,89 | **1,10** |
| 2013–2019 | 24 ay | 1,31 | 0,65 | 4,61 | **0,28** | 1,73 | **0,76** |
| 2005–2012 | 12 ay | 0,54 | 0,36 | 2,41 | **0,22** | 0,64 | **0,85** |
| 2005–2012 | 24 ay | 0,86 | 0,67 | 2,71 | **0,32** | 1,12 | **0,77** |

![Birikimli batma](cumulative_default.png)

- **Hangi makro kanal?** (50 bin kredilik örneklem, 24 ay) Makro sabitken tahmin %0,64. Yalnız işsizlik gerçek yolu izlerse
  %1,36, yalnız ev fiyatı izlerse %0,58, hepsi birlikte %1,30. Tahmindeki artış işsizlikten geliyor; ev fiyatı artışı az düşürüyor.
- **COVID öncesi sapma:** Şubat 2018 portföyünde 24 aylık oran 2013–2019'da 0,69, 2005–2012'de 0,94. Asıl grupta model COVID'den
  önce de az tahmin ediyordu; 24 aylık 0,76'lık oranı yalnız COVID'e bağlamak doğru olmaz.
- **Erken kapanış:** 24 ayda model %45,5, gerçekleşen %51,1 (oran 0,89). Makro sabit kalsaydı tahmin %30,3 olurdu; faiz düşüşünün
  yarattığı dalgayı model büyük ölçüde yakaladı ([şekil](cumulative_prepay.png)).
- **Kuşak:** ham ve arındırılmış batma 2013–2019 içinde en yüksek 2018 kuşağında; model de öyle sıralıyor ([şekil](cohort_default.png)).
  Eyalet kırılımı: `breakdown_state.csv`.

### Arındırma kuralına duyarlılık

2013–2019, 24 aylık birikimli batma:

| Tanım | Kural | Batma % | Tahmin/gerçek |
|---|---|---|---|
| `raw` | muafiyet yok | 4,61 | 0,28 |
| `c_onset` | F ayları ve C'nin yalnız ilk ayı muaf | 1,83 | 0,71 |
| **`adjusted` (ana)** | F ya da C olan ay muaf | 1,73 | 0,76 |
| `grace3` | ana kural + F bittikten sonra 3 ay | 0,86 | 1,52 |
| `ever_assisted` | F/C almış kredi yalnız zararlı kapanışta batar | 0,21 | 6,22 |

Yani "model arındırılmış batmayı doğru tahmin etti" **denemez**: makul iki kural arasında oran 0,76'dan 1,52'ye çıkıyor. Sağlam
olan sonuç, ham tanımla farkın büyük olması ve bunun çoğunun ertelemeden gelmesidir.

## Sıralama: kredi-ay AUC'si

"Ay içi", her ayın kendi AUC'sinin olay sayısıyla ağırlıklı ortalamasıdır; makronun aydan aya değişmesinin etkisini çıkarır.

| Portföy, dönem | Tanım | Batma AUC | Batma, ay içi | Erken kapanış AUC |
|---|---|---|---|---|
| Test, 2010–2012 kuşakları (mevcut sonuç) | ham | 0,840 | – | 0,675 |
| 2013–2019, COVID öncesi 24 ay | ham | 0,824 | 0,826 | 0,615 |
| 2013–2019, COVID 24 ay | ham | 0,781 | 0,734 | 0,643 |
| 2013–2019, COVID 24 ay | arındırılmış | 0,723 | 0,745 | 0,640 |
| 2005–2012, COVID öncesi 24 ay | ham | 0,833 | 0,834 | 0,589 |
| 2005–2012, COVID 24 ay | ham | 0,719 | 0,699 | 0,596 |
| 2005–2012, COVID 24 ay | arındırılmış | 0,704 | 0,706 | 0,596 |

Test AUC'si kredilerin bütün ömrünü, buradakiler 24 aylık bir pencereyi kapsar. Asıl kıyas bu yüzden COVID öncesi portföyledir.
Düşüş arındırılmış tanımda da var; yalnız erteleme etiketiyle açıklanamaz.

## İzleme: ne zaman fark edilirdi?

Referans 2019'un tamamı, 2013–2019 kuşakları. PSI eşikleri 0,10 ve 0,25.

| Sinyal | ≥ 0,10 | ≥ 0,25 | 2019'daki en yüksek | Yorum |
|---|---|---|---|---|
| Kalibre batma skoru | Mart 2020 (0,101) | Nisan 2020 (1,64) | 0,06 | en temiz sinyal; Mart kıl payı |
| İşsizlik değişimi | Şubat 2020 | Mart 2020 | 0,04 | 0,10'u şoktan bir ay önce aştı; 0,25 temiz |
| Eyalet işsizliği | 2019'da da aşıyor | 2019'da da aşıyor | 1,06 | eşik bu değişkende işe yaramıyor |
| Faiz farkı | 2019'da da aşıyor | 2019'da da aşıyor | 0,77 | eşik bu değişkende işe yaramıyor |
| Güncel LTV | Ocak 2021 | Nisan 2021 | 0,00 | geç; ev fiyatı artışı |
| Kredi yaşı | Mayıs 2020 | Temmuz 2020 | 0,10 | yapay: 2019'dan sonra yeni kredi yok |

Başlangıç özelliklerinin (skor, DTI, LTV, vade vb.) hiçbiri Aralık 2022'ye kadar 0,10'u geçmedi. 2005–2012'de skor iki eşiği
de Nisan 2020'de aştı.

`psi_crossings.csv` aşımları Mart 2020'den itibaren arar; bu yüzden işsizlik değişimi orada Mart görünür. 2019 hem referans hem
"normal oynama" ölçüsüdür; bu nedenle 2019 değerleri iyimserdir ve yanlış alarm oranı olarak okunmamalıdır.

![PSI](psi_heatmap.png)

**Gerçekleşen/tahmin alarmı** (2019 oranına göre beklenenin ±3√beklenen dışı):

- **Mart–Mayıs 2020: ters yönde alarm.** İşsizlik sıçrayınca model hemen yükseldi, 90+ ise tanımı gereği en erken üç ay sonra
  oluşabilir. Nisan'da beklenen 1.145, gerçekleşen 206.
- **Haziran 2020 (4. ay): asıl patlama.** Beklenen 824, gerçekleşen 8.487.
- 30+ gün gecikenlerin payı Mart'ta %1,3'ten Nisan'da %4,1'e çıktı; 90+ etiketinden iki ay önce görünen bir belirti.
- Arındırılmış tanımda batma Eylül–Kasım 2021'de ikinci bir tepe yaptı: ertelemeler bitince hâlâ 90+ olanlar sayılmaya başladı.
- Ham alarm Aralık 2021–Aralık 2022 arasında her ay yukarı yönde çaldı: ertelemeler azaldıktan sonra da model az tahmin etti.
- Alarm 2019'da da bir kez (Şubat) çaldı; yanlış alarm payı sıfır değil.

![Aylık batma oranı](monthly_default_rate.png)

**Gecikme payı:** aylar verinin ait olduğu aydır. Eyalet işsizliği izleyen ay, ev fiyat endeksi çeyrek bittikten sonra yayımlanır;
uygulamada uyarı bu kadar geç gelirdi. PSI "girdi değişti" der, "model şu yönde yanılıyor" demez.

## Yan bulgu: Porto Riko

2005–2012'nin tahmini Kasım 2021'de tek aylık bir sıçrama yapıyor (47; komşu aylar 29). Neden: Porto Riko için eyalet işsizliği
yok, yerine ABD oranı kullanılıyor. Aralık 2017'de, Maria Kasırgası'ndan sonra, eğitim kuşaklarındaki Porto Riko kredilerinin
%10,4'ü batmıştı ve ABD işsizliği %4,1'di. Kasım 2021'de oran yine %4,1. Olası açıklama, modelin "Porto Riko + %4,1" birleşimini ezberlemesi;
kanıtlanmış değil (Şubat 2018'de de işsizlik %4,1'di, o ay böyle bir sıçrama yoktu).
24 aylık portföy tahminine etkisi 2013–2019'da 0,005, 2005–2012'de 0,05 puan. Model dondurulduğu için düzeltilmedi.

## Yöntem

- **Veri:** Fannie Mae, kredi bazında %5 hash örneklemi; mevcut `prepare_data.py` fonksiyonları import edildi. Gözlem Aralık 2022'ye uzatıldı.
- **Portföy:** Şubat 2020'de açık ve o aya kadar ham tanımla hiç olay yaşamamış krediler. 1. ay = Mart 2020.
- **Arındırma:** 102 = F ya da 106 = C olan ayda 90+ sayılmaz; erteleme bitince hâlâ 90+ ise o ay batmadır. Zararla kapanış
  bütün tanımlarda batmadır, çünkü kayıp gerçekleşmiştir.
- **Tahmin:** kalibre LightGBM; her ayın özellikleri `stres.makro_ozellikleri` ile gerçek makrodan, zincirleme `stres.py` ile aynı formül.
  Sabit makro: `stres.senaryo_calistir`, sıfır şok.
- **Kontrol:** yeni hat eski makroyla çalıştırıldığında Haziran 2019'da kayıtlı eğitim seti özelliklerini ve test olasılıklarını
  sıfır farkla üretti.
- **Erteleme alanları:** Nisan 2020'den itibaren bütün kuşaklarda dolu; daha önce yalnız 2019'un son iki çeyreğinde dolu. C ilk kez
  Temmuz 2020'de. Alan 83 (Loan Holdback) hep boş, kullanılmadı.

## Sınırlamalar

- **Koşullu tahmin:** gerçek makro yolu Şubat 2020'de bilinmiyordu. "Sabit makro" satırı bilgisiz tahmine daha yakındır.
- **Makro revizyonu:** FRED'in bugünkü sürümü kullanıldı. Eski dosyayla 2004–2020 farkı: işsizlik ve faiz aynı, ev fiyat endeksinde
  ortalama mutlak fark %0,1, en büyük %2,9 (`macro_revision.csv`).
- Mart 2020 ertelemeleri çoğu kuşakta görünmüyor; etkisi küçüktür, çünkü o ay başlayan gecikme 90+'ya en erken Haziran'da ulaşır.
- Model ham tanımla eğitildi. Arındırılmış tanımla kıyas, modelin öğrenmediği bir hedefe göredir.
- Porto Riko, Guam ve Virjin Adaları'nda eyalet makrosu yok; ulusal işsizlik ve değişmeyen ev fiyatı kullanılır.
- 160 yeni kredide modelin eğitimde görmediği sigorta türü (kod 3) var; model bunu eksik değer sayar.
- Tek kriz, tek ülke, tek veri sağlayıcı. Eşikler ve 3 ay ek süre geleneksel seçimlerdir, veriden ayarlanmadı.

## Dosyalar

Bütün tablolar topludur. **Küçük hücre kuralı kredi ve olay sayısına uygulanır:** 30'dan az kredi ya da 30'dan az olay (batma, erken
kapanış, erteleme, sonuç) içeren hücre gizlidir. Boş hücre sıfır demek değildir. Gizlenen sayı çıkarmayla da bulunamasın diye:

- `realized_curves.csv`: ardışık aylar, aralarında en az 30 olay olana kadar birleştirilir. `defaults` ve `prepayments` bir önceki dolu
  aydan bu yana olan sayıdır; `loans` portföyün başlangıç büyüklüğüdür. COVID öncesi portföyde yalnız 12. ve 24. ay verilir.
- `monthly_performance.csv`: eğrilerde birleştirilen aylar burada da gizlidir.
- Aylık kredi sayıları 100'e yuvarlanır, oranlar az ondalıkla yazılır; yoksa payda ve aylık olay sayısı geri hesaplanabilirdi.
- Ham dışındaki tanımlarda olay sayıları 10'a yuvarlanır ve oranlar bu yuvarlı sayıdan türetilir; iki tanımın farkı da küçük bir
  hücre olabilir. `level_comparison.csv`'de orana etkisi en çok 0,02'dir (12 aylık
  `ever_assisted`'da 0,03). `breakdown_*.csv`'de küçük kuşak ve eyaletlerde etki daha büyüktür (ör. 2006 kuşağında 0,2 puan).
- `breakdown_*.csv`: 30'dan az kredili eyaletler birleştirilir (`GU+VI`). Gizlenen olayların toplamı 30'un altındaysa en küçük
  komşu da gizlenir. 2005–2012'de küçük eyaletlerin çoğunda gerçekleşen oran bu yüzden boştur.
- `outcome_after_90plus.csv`: küçük kategoriler tek `pooled_pct` hücresindedir; hangileri olduğu `pooled_categories`'dedir.
- `assistance_fill.csv`: ertelemesi 30 kredinin altındaki hücreler (sıfır dahil) boştur. Alan doluluğu olay değildir; tamamen boş alan 0 yazılır.

| Dosya | İçerik |
|---|---|
| `data_quarters.csv`, `assistance_fill.csv`, `macro_revision.csv` | veri, erteleme alanlarının doluluğu, makro farkı |
| `realized_curves.csv`, `predicted_curves.csv`, `level_comparison.csv` | birikimli eğriler ve seviye karşılaştırması |
| `default_status_at_event.csv`, `outcome_after_90plus.csv` | batma ayındaki erteleme durumu, 90+ sonrası sonuç |
| `ranking_auc.csv`, `breakdown_cohort.csv`, `breakdown_state.csv` | sıralama, kuşak ve eyalet kırılımları |
| `macro_channels.csv`, `macro_path.csv` | makro kanalları ve portföyün gördüğü makro yol |
| `psi_monthly.csv`, `psi_crossings.csv`, `monthly_performance.csv` | izleme |
| `puerto_rico_check.csv`, `puerto_rico_effect.csv` | Porto Riko yan bulgusu |

Yeniden üretmek için (proje kökünden, sırayla):

```
python src/covid/prepare_covid_data.py      # ~35 dk, geçici ~20 GB disk
python src/covid/fetch_covid_macro.py
python src/covid/covid_data_summary.py
python src/covid/covid_outcomes.py          # ~4 dk
python src/covid/covid_forecast.py          # ~35 dk
python src/covid/covid_monitoring.py
python src/covid/covid_report.py            # ~15 dk
python src/covid/covid_side_checks.py       # Porto Riko ve eski hatla birebirlik kontrolü
python src/covid/covid_publish.py           # ~10 sn; küçük hücre kuralı + reports/covid/ tabloları ve şekilleri
```

İlk betikler tam tabloları git dışındaki `data/covid/full/` altına yazar; `reports/covid/` altına yalnız `covid_publish.py` yazar.
Veri ve tahmin betikleri var olan çıktıyı atlar. Girdi (kredi verisi, makro, olay tanımı) değişirse önce `data/covid/scores/` ve
`data/covid/fixed_macro_curves.csv` silinmelidir; yoksa eski skorlar kullanılır.
