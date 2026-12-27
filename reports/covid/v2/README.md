# Eğitim penceresi deneyi: model-v2

> **Test sonrası, keşif amaçlı.** Teslim edilen model `model-v1`'dir; API ve arayüz onu kullanır. `model-v2` yalnız bu deney içindir.

**Soru:** Daha fazla ve daha yeni veriyle eğitilmiş bir model, yeni bir krizde (COVID) `model-v1`'den daha iyi davranır mı?

**Kısa cevap: Hayır, daha iyi davrandığı gösterilemedi.** İki modelin de görmediği 2018–2019 kuşaklarında, önceden yazılan kurallara göre:

| | v1 | v2 | Önceden belirlenen kurala göre |
|---|---|---|---|
| **Sıralama**, aynı ay içi batma AUC'si, ham | 0,727 | 0,733 | fark +0,0055 [0,0038; 0,0073] |
| **Sıralama**, arındırılmış | 0,733 | 0,734 | fark +0,0012 [−0,0014; 0,0039], tohum açıklığı 0,0025 |
| | | | **ayırt edilemez** |
| **Seviye**, tahmin/gerçekleşen, ham | 0,32 | 0,45 | v2 daha yakın |
| **Seviye**, arındırılmış | 0,82 | 1,17 | fark 0,05'in altında: eşit |
| | | | beş tanımın tamamında **tanıma bağlı** |

v2 COVID'de v1'den daha çok batma tahmin etti. Toplam seviye farkı büyük ölçüde kalibrasyon yılından geliyor; Florida ve Porto Riko'daki
tek aylık sıçramalar ise büyük olasılıkla eğitim verisinden (aşağıda).

Sıralama kuralının uygulanışı: farkın iki tanımdan **birinde** bile tohum açıklığından küçük olması "ayırt edilemez" için yeterli sayıldı (kod
COVID sonucu görülmeden böyle yazıldı). Diğer okumada sonuç "yok ya da tanıma bağlı" olurdu; iki okumada da kazanan yok.

<!-- PRESPECIFIED:START -->
## Önceden belirlenen

Bu bölüm 27 Aralık 2026'da, model-v2 ile Şubat 2020 sonrasına ait **hiçbir tahmin üretilmeden önce** yazıldı ve sonra değiştirilmedi.
SHA-256'sı `prespecified_sha256.txt`'de kayıtlıdır; tahmin betiği bölüm ya da model dosyaları değiştiyse çalışmaz. model-v1'in COVID
sonuçları bu bölüm yazılırken biliniyordu (1. aşama).

**Modeller**
- v1: 2005–2008 kuşakları, kalibrasyon 2009. Dondurulmuş; skorları 1. aşamadan okunur.
- v2: aynı tarif, 2005–2016 kuşakları, kalibrasyon 2017. Ana sonuç tohum 42. Tohum 43 ve 44 yalnız yayılımı gösterir; aralarından seçim yapılmaz.

**Portföy, tanımlar, makro:** 1. aşamanın aynısı. Şubat 2020'de açık ve olay yaşamamış krediler, 1. ay = Mart 2020; `raw`, `adjusted`, `grace3`,
`c_onset`, `ever_assisted` tanımları; gerçekleşen makro yolu (koşullu tahmin).

**Asıl karşılaştırma:** 2018–2019 kuşakları (iki modelin de hiç görmediği), 24 ay, v2 tohum 42 ile v1.

1. **Sıralama (asıl metrik):** aynı ay içi batma AUC'si, `raw` ve `adjusted`. Fark = v2 − v1. Kredi bazında eşli bootstrap (500 tekrar,
   tohum 42), %95 yüzdelik aralık.
   - "v2 daha iyi": iki tanımda da aralığın tamamı 0'ın üstünde. "v1 daha iyi": iki tanımda da tamamı 0'ın altında. Diğer durumlar: "sonuç yok
     ya da tanıma bağlı".
   - Fark, üç v2 tohumunun en büyük ve en küçük değeri arasındaki açıklıktan küçükse aralık ne olursa olsun "ayırt edilemez" yazılır.
2. **Seviye:** 24 aylık tahmin/gerçekleşen oranı; uzaklık = |ln(oran)|, küçük olan iyidir. Beş tanım da raporlanır.
   - Beş tanımda da aynı model yakınsa o model "daha iyi", değilse "tanıma bağlı" yazılır. 0,05'ten küçük uzaklık farkı eşitlik sayılır.

Sıralama ve seviye ayrı ayrı yargılanır; tek bir "kazanan" puanı üretilmez.

**İkincil (betimleyici, yargı kuralı yok)**
- 12 ay; 24 aylık düz kredi-ay AUC'si; erken kapanışın seviyesi ve sıralaması.
- Kuşak grupları: 2013–2016 (Şubat 2020'ye kadarki geçmişi v2 eğitiminde), 2017 (v2 kalibrasyonunda), 2018–2019 (görülmedi), 2013–2019 toplamı.
  2005–2012 yalnız ek tablodur; v2 bu kuşakların tamamıyla, v1 bir kısmıyla eğitildi.
- **Porto Riko hariç:** asıl karşılaştırmanın (2018–2019, 24 ay, sıralama ve seviye) Porto Riko kredileri çıkarılarak tekrarı. Gerekçe: Porto
  Riko'nun eyalet işsizliği yok, ABD oranı kullanılıyor (1. aşama), ve v2 2017 kasırga dalgasını eğitimde gördü (2017 doğrulaması). Asıl
  karşılaştırma değişmez.
- Makro kanalları: sabit makro, yalnız işsizlik, yalnız ev fiyatı (1. aşamadaki 50 bin kredilik örneklem).
- PSI: her modelin kendi kalibre batma skoruyla, referans 2019, eşikler 0,10 ve 0,25; aylık gerçekleşen/tahmin alarmı.
- **Kalibrasyonun payı:** iki model kalibrasyonsuz, ayrıca v2 v1'in kalibrasyon katsayılarıyla. Kalibrasyon yılı da değiştiği için seviye farkı tek
  başına eğitim verisine atfedilemez; AUC farkı atfedilebilir (Platt aynı aydaki sırayı değiştirmez).
- Şubat 2018 portföyü: v2 için **örneklem içi** (o ayların çoğu eğitiminde). v2'nin başarısının kanıtı sayılmaz.

**Yapılmayacaklar:** COVID sonucuna bakarak yeniden eğitim, ayar, tohum ya da kural değişikliği. Sonradan akla gelen analizler "Sonradan eklenen
analizler" başlığında durur.
<!-- PRESPECIFIED:END -->

Dondurma kaydı: bölüm, COVID tahmininden önce bir kez güncellendi ("Porto Riko hariç" maddesi, kullanıcı isteği). Önceki SHA-256
`802fa9e4…`; geçerli olan `prespecified_sha256.txt`'dedir. Model dosyaları değişmedi.

## Eğitim ve 2017 doğrulaması (COVID testinden önce)

**Eğitim seti:** 3.659.909 satır, 46.600 batma (v1: 972.192 satır, 35.386 batma). Batmaların %76'sı yine 2005–2008 kuşaklarından.

| 2017 kuşağı | v1 | v2, tohum 42 | v2, tohum 43 / 44 |
|---|---|---|---|
| Ağaç sayısı | 899 | 1.873 | 1.952 / 2.331 |
| Batma AUC | 0,837 | **0,880** | 0,879 / 0,879 |
| Erken kapanış AUC | 0,698 | 0,716 | 0,716 / 0,716 |
| Batma tahmin/gerçek, kalibrasyonsuz | 0,67 | 0,84 | 0,83 / 0,82 |
| Batma tahmin/gerçek, kalibre | 0,47 | 1,00 (örneklem içi) | 1,00 / 1,00 |
| En riskli %10'un yakaladığı batma | %49 | %61 | %61 / %61 |

**AUC farkının çoğu kasırgalardan geliyor.** 2013–2016 kuşakları 2017 kuşağıyla aynı takvim aylarını yaşadı; v2, 2017 kasırgalarının TX, FL ve
PR'deki etkisini eğitimde gördü. Bu eyaletlerin Kasım 2017 – Mart 2018 ayları çıkarılınca fark 0,043'ten 0,013'e iniyor (0,852 → 0,865). 2017
doğrulaması bu yüzden v2 için iyimserdir ve yeni bir krizdeki başarının kanıtı değildir.

**Tarifte birebir aynı olmayanlar**
- `bolum` etiketi ve satır sırası (`kredi_id, ay`) bu deneyde belirlenir; v1'in satır sırası DuckDB'nin verdiği sıraydı.
- 2005–2012 satırları da kesilmiş veriden yeniden kuruldu. Hazır veri setinde 11 kredinin (hepsi v1'in test bölümünde) yaşı, Şubat 2020'den sonraki bir kayıt yüzünden 1 ay
  farklıydı. Kalan her şey birebir aynı (2.537.245 satır).
- Kalibrasyon yılı v1'de 2009, v2'de 2017 (tarif aynı, yıl zorunlu olarak farklı).

## Bulgular

Aksi yazmıyorsa 2018–2019 kuşakları (168.229 kredi), 24 ay, v2 tohum 42. Kontrol: v1 sayıları 1. aşamayla aynı (96 satır).

### 1. Sıralama: ayırt edilemez
![Sıralama](ranking_auc.png)

- Ham tanımda v2 küçük ama istatistiksel olarak net biçimde önde. Arındırılmış tanımda fark sıfırdan ayrılmıyor ve yalnız tohum değiştirmenin
  yarattığı oynamadan küçük. Kural iki tanımı birden istediği için sonuç "ayırt edilemez".
- 2017 doğrulamasındaki AUC üstünlüğü (0,837 → 0,880) COVID'e **taşınmadı**.
- Geçmişi v2'nin eğitiminde olan 2013–2016'da da fark küçük (+0,001 ham, +0,003 arındırılmış). 2017'de arındırılmışta v1 önde (0,729 / 0,726).
- Aylar arası etkiyi de içeren düz AUC'de yön tanıma göre değişiyor: ham 0,777 / 0,762 (v1 önde), arındırılmış 0,705 / 0,721 (v2 önde).
- Erken kapanışta v2 biraz önde (aynı ay içi 0,630 / 0,642).

### 2. Seviye: tanıma bağlı
![Seviye](level_ratio.png)

v2, 24 ayda %2,68 batma tahmin etti, v1 %1,87. Hangisinin gerçeğe yakın olduğu "batma"nın tanımına bağlı: ham ve `c_onset`'te v2, `grace3` ve
`ever_assisted`'da v1 yakın, arındırılmışta eşitler. İki model de ham tanımdaki patlamanın yarısını bile tahmin etmedi.
Erken kapanışta v1 daha yakın (0,90 / 0,82).

### 3. Toplam seviye farkı büyük ölçüde kalibrasyondan

| Arındırılmış, tahmin/gerçekleşen | v1 | v2 |
|---|---|---|
| Kendi kalibrasyonu (2009 / 2017) | 0,82 | 1,17 |
| Kalibrasyonsuz | 0,96 | 0,92 |
| İkisi de v1'in kalibrasyonuyla | 0,82 | 0,79 |

Kalibrasyon çıkarılınca iki model neredeyse aynı toplam seviyeyi veriyor: sekiz kuşak yılı daha veri eklemek toplam batma tahminini
yükseltmedi. Bu, dağılımın aynı olduğu anlamına gelmez; v2'nin tahmininin bir kısmı Florida'da iki aya yığılmış (sonradan eklenen analiz).

### 4. Aynı mekanizma, benzer uyarı zamanı (2013–2019 kuşakları)
- İki modelde de tahmini yükselten işsizlik. 24 ay: makro sabitken v1 %0,64, v2 %0,91; yalnız işsizlik gerçek yolu izlerse %1,36 ve
  %1,91. Ev fiyatı kanalı ikisinde de zayıf.
- Skor PSI'si iki modelde de Nisan 2020'de 0,25'i aşıyor (v1 1,64; v2 1,04). 0,10 eşiğini v1 Mart'ta (kıl payı), v2 Nisan'da geçiyor.
- Ham batma alarmı ikisinde de Haziran 2020'de. Arındırılmış tanımda v2 Temmuz'da, v1 Eylül'de uyarıyor.

### 5. Porto Riko hariç
Sonuç aynı: sıralama ayırt edilemez, seviye tanıma bağlı. Bu kuşaklarda yalnız 255 Porto Riko kredisi var. Birkaç batma çıkarma yoluyla bulunmasın
diye bu satırlarda olay sayısı ve gerçekleşen oran, ham dışındaki tanımlarda tahmin/gerçekleşen oranı da yazılmadı.

### 6. Şubat 2018 portföyü, 2013–2019 kuşakları (v2 için örneklem içi)
v2 burada çok daha iyi (aynı ay içi AUC 0,826 / 0,888, seviye 0,69 / 1,18), ama o ayların çoğu eğitimindeydi. Başarı kanıtı **değildir**.

## Sonradan eklenen analizler

Bunlar önceden belirlenmedi; sonuç görüldükten sonra, aylık grafikteki iki sıçramayı açıklamak için yapıldı. Yargıları değiştirmez.

### v2, Irma Kasırgası'nı "Florida'da %4,0 işsizlik" olarak ezberlemiş görünüyor
![Aylık batma oranı](monthly_default_rate.png)

- Irma'dan sonra Florida'da batma arttı ve işsizlik o aylarda %3,9–4,1 idi. v2'nin eğitim verisinde Florida'nın aylık batma oranı işsizlik %4,0
  iken **%1,11**, %4,2–4,9 iken %0,03. Modelde kasırga bilgisi yok; en olası açıklama, v2'nin artışı işsizlik değerine bağlaması. Kanıt güçlü
  ama dolaylı: yeniden eğitimle sınanmadı.
- Florida işsizliği COVID'de iki kez daha %4,0 oldu. v2'nin Florida için beklediği batma: Şubat 2021'de 32, **Mart 2020'de 448, Ekim 2021'de 567**.
  v1'de aynı aylar 23, 23 ve 24.
- Aynı şey Porto Riko'da Kasım 2021'de oldu (ABD işsizliği %4,1): 1.272 kredi için beklenen batma v1'de 10, v2'de 232.
- Florida çıkarılınca v2'nin 24 aylık tahmini %2,68'den %2,35'e iniyor; arındırılmış oran 1,17 → 1,07, ham oran 0,45 → 0,41. Yani v2'nin ham
  tanımdaki yakınlığının bir kısmı büyük olasılıkla **yanlış nedenle** oluşmuş.

**Ders:** daha çok ve daha yeni veri, yeni kriz bilgisi değil, büyük olasılıkla yerel bir afetin izini getirdi. Batmaların %76'sı yine 2005–2008 kuşaklarındandı.

## Sınırlamalar

- Tek kriz ve çok sayıda ikincil karşılaştırma var; yargı yalnız önceden belirlenen iki ölçüye dayanır.
- Bootstrap aralığı kredi örneklemesini kapsar, eğitimin rastlantısallığını kapsamaz; o yüzden üç tohum ayrıca verildi. v1'in tek tohumu var.
- Gerçekleşen makro Şubat 2020'de bilinmiyordu (koşullu tahmin). 1. aşamanın sınırlamaları burada da geçerli.
- Kalibrasyon yılı 2017, kasırga dalgasını içeriyor; v2'nin yüksek seviyesinde bunun payı ayrıca ölçülmedi.

- **Hazır veri setinde küçük bir kesim sonrası iz var; v1'in eğitimini etkilemiyor.** `build_dataset.py` kredinin başlangıç ayını bütün
  kayıtlarından bulur. 11 kredinin yaşı, Şubat 2020'den sonraki bir kayıt yüzünden 1 ay kaymış; bazılarında güncel LTV ya da işsizlik değişimi de
  çok az farklı. Bu kredilerin **hepsi 2010–2012 kuşaklarında, yani v1'in test bölümünde** (57 satır, 1,14 milyonda); v1'in eğitim ve doğrulama
  setlerinde hiç yok. Test sonucuna etkisi ihmal edilebilir, sonuçlar değiştirilmedi. v2'nin eğitim setinde bu iz yok.

## Dosyalar ve yeniden üretme

| Dosya | İçerik |
|---|---|
| `verdicts.csv`, `bootstrap.csv` | önceden belirlenen yargılar ve AUC farkı aralıkları |
| `level.csv`, `ranking.csv` | bütün kuşak, tanım, ufuk ve kalibrasyonlar |
| `macro_channels.csv`, `score_psi*.csv`, `monthly_performance.csv`, `predicted_curves.csv` | ikincil analizler |
| `validation_2017*.csv` | 2017 doğrulaması |
| `posthoc_*.csv` | sonradan eklenen eyalet analizi |

```
python src/covid/v2/build_v2_dataset.py    # sonra: train_v2, prespecified, validate_v2, score_v2 (~2 saat), compare_v2, posthoc_v2, publish_v2
```
Küçük hücre kuralı 1. aşamadaki gibidir (30'dan az kredi ya da olay yazılmaz; ham dışı tanımlarda olay sayısı 10'a yuvarlı).
