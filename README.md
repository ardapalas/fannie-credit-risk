# Fannie Mae Konut Kredisi Risk Modeli

İKÜ Matematik-Bilgisayar bitirme projesi. Bir konut kredisinin batıp batmayacağını ve **ne zaman**
batacağını aylık bazda tahmin eden ayrık zamanlı hazard modeli; erken kapanış ayrı bir yarışan risk.
Nihai model: kalibre LightGBM (etiket `model-v1`, dondurulmuş).

> **Veri lisansı:** Fannie Mae Single-Family Loan Performance verisi paylaşılamaz. Bu repoda veri,
> model dosyaları ve kredi bazında hiçbir kayıt yoktur; sadece kod ve toplulaştırılmış sonuçlar
> (`reports/`) bulunur. Kodu çalıştırmak için veriyi Fannie Mae'den kendiniz indirmeniz gerekir.

## Arayüz

| Genel bakış | Kuşaklar |
|---|---|
| ![Genel bakış: 32 kuşağın birikimli batma eğrileri ve temel sayılar](docs/screenshots/genel-bakis.png) | ![Kuşaklar: kuşak bazında battı oranı ve birikimli eğriler](docs/screenshots/kusaklar.png) |
| **Eyalet haritası** | **Senaryo analizi** |
| ![Eyalet haritası: 2007 kredilerinin eyalet bazında battı oranı](docs/screenshots/eyalet-haritasi.png) | ![Senaryo analizi: makro şoklar altında birikimli batma ve erken kapanış](docs/screenshots/senaryo-analizi.png) |
| **Kredi değerlendirme** | **Soru-cevap** |
| ![Kredi değerlendirme: "Orta risk" örneğiyle 60 aylık olasılıklar ve en etkili özellikler](docs/screenshots/kredi-degerlendirme.png) | ![Soru-cevap: "Test döneminde batma AUC'si en yüksek model hangisi?" sorusu ve cevabı](docs/screenshots/soru-cevap.png) |

**Risk notu** (kredi değerlendirme sayfasında)

![Risk notu: sentetik "Orta risk" kredisi için üretilen, sayıları ve etkenleri doğrulanmış kısa metin](docs/screenshots/risk-notu.png)

Arayüz yalnızca toplulaştırılmış veri gösterir; kredi değerlendirme sayfası girilen krediyi canlı hesaplar ve
saklamaz (görüntülerdeki kredi sentetik "Orta risk" örneğidir, gerçek bir kredi değil). Soru-cevap ve risk notu
görüntülerindeki metinler gerçek LLM çıktısıdır, elle değiştirilmemiştir.
Çalıştırma adımları: [Arayüz (React)](#arayüz-react).

## Kurulum

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # değerleri doldurun; .env asla commit edilmez
```

## Backend (FastAPI)

Backend sadece **toplulaştırılmış** veri sunar (vintage eğrileri, kuşak ve eyalet özetleri, model
metrikleri, önceden hesaplanmış stres senaryoları). 30'dan az kredi içeren hücreler gizlenir.

### 1. Veritabanı

PostgreSQL (Docker gerekli):

```powershell
docker compose up -d
```

API varsayılan olarak `.env`'deki `DATABASE_URL`'yi kullanır. Kullanıcı ve şifre `POSTGRES_*`
değerleriyle aynı olmalı (şifresiz örnek, `.env.example`'da):

```
POSTGRES_USER=kredi
POSTGRES_PASSWORD=SIFRE_BURAYA
POSTGRES_DB=kredi_riski
POSTGRES_PORT=5432
DATABASE_URL=postgresql+psycopg://kredi:SIFRE_BURAYA@localhost:5432/kredi_riski
```

`DATABASE_URL` tanımlı değilse yerel geliştirme için `data/api.db` (SQLite) kullanılır.
Testler her zaman bellek içi SQLite kullanır.

### 2. Verileri veritabanına yazma

Model eğitilmez; dondurulmuş modeller ve kayıtlı sonuçlar okunur.

```powershell
python src/export/statik_export.py     # vintage_egri, kusak_ozet, eyalet_ozet, model_metrik (~1 dk)
python src/export/senaryo_izgara.py    # senaryo_sonuc: 48 senaryo (~2 saat)
```

Senaryo ızgarası uzun sürer; yarıda kalırsa aynı komutu tekrar çalıştırın, hesaplanmış senaryolar
atlanır.

Izgara SQLite'ta (`data/api.db`) hesaplandıysa Postgres'e kopyalayın (`DATABASE_URL` Postgres'i
göstermeli). Script tablo değerlerini de karşılaştırır; ızgara eksikse kopyalamaz:

```powershell
python src/export/postgrese_kopyala.py                # senaryo_sonuc kopyala + tüm tabloları karşılaştır
python src/export/postgrese_kopyala.py --karsilastir  # sadece karşılaştır, yazmaz
```

### 3. API'yi çalıştırma

```powershell
uvicorn api.main:app --reload
```

Swagger arayüzü: <http://localhost:8000/docs>

| Endpoint | Açıklama |
|---|---|
| `GET /health` | Sağlık kontrolü, hesaplanmış senaryo sayısı |
| `GET /vintages?ceyrek=&olay=` | Kuşak bazında birikimli batma / erken kapanış eğrileri (gerçek ve model) |
| `GET /cohorts` | Kuşak (çeyrek) özetleri |
| `GET /states?yil=` | Eyalet × yıl battı oranları (küçük hücreler gizli) |
| `GET /model/metrics?bolum=` | Doğrulama ve test metrikleri |
| `GET /scenarios?issizlik=&ev_fiyati=&faiz=` | Izgaradaki en yakın stres senaryosu; aralık dışı değer 422 |
| `POST /loans/evaluate` | Tek bir kredinin 60 aylık batma / erken kapanış olasılıkları ve en etkili 8 özellik (canlı hesap, kredi saklanmaz) |
| `GET /loans/options` | Değerlendirme formu için geçerli kodlar, aralıklar, eğitimde görülen kombinasyonlar, makro ayları ve örnek kredi |

### Docker ile çalıştırma

Veritabanı ve API birlikte konteynerde çalışır. `.env` dosyasında `POSTGRES_*` değerleri tanımlı
olmalı (bkz. `.env.example`); API'nin `DATABASE_URL`'si compose içinde bu değerlerden kurulur.

```powershell
docker compose up -d --build     # db + api; api, db sağlıklı olunca başlar
docker compose ps                # durum
docker compose logs -f api       # API logları
docker compose down              # durdur (veri "pgdata" volume'unda kalır)
```

API: <http://localhost:8000/docs>. Veritabanı konteynerde boşsa tabloları host'tan doldurun
(`.env`'deki `DATABASE_URL` `localhost`'u gösterir, compose 5432 portunu dışarı açar):

```powershell
python src/export/statik_export.py
python src/export/senaryo_izgara.py     # veya SQLite'tan: python src/export/postgrese_kopyala.py
```

- İmaja sadece `api/`, `requirements-api.txt` ve `POST /loans/evaluate`'in yeniden kullandığı 7 model
  dosyası (`src/model/` ve `src/data/prepare_data.py`, kod — veri değil) girer (`.dockerignore` beyaz liste).
  Fannie verisi, `.env`, `models/`, notebook'lar ve raporlar imajda yoktur.
- `requirements-api.txt` sadece API'nin ve model yüklemenin ihtiyacı olan paketleri içerir (imaj
  ~740 MB; `requirements.txt` ile ~3 GB). Sürümler `requirements.txt` ile birebir aynıdır: dondurulmuş
  modeller aynı lightgbm / scikit-learn / pandas sürümleriyle yüklenmelidir.
- `models/` konteynere **salt okunur** volume olarak bağlanır (`/app/models`); modeller dondurulmuştur.
- Konteyner root olmayan `uygulama` kullanıcısıyla çalışır.

### Kredi değerlendirme (`POST /loans/evaluate`)

Kredi, değerlendirme ayında verilmiş sayılır; makro koşullar (eyalet işsizliği, ev fiyat endeksi, 30 yıllık
faiz) o ayın seviyesinde sabit tutulur, isteğe bağlı şoklar ilk 12 ayda doğrusal uygulanır. Dondurulmuş
kalibre LightGBM 60 ayın aylık olasılıklarını üretir; yarışan risk zinciri `S(t) = Π(1 − q_batma − q_erken)`.
Açıklama: 24. ayda batma sınıfı için LightGBM `pred_contrib` (ham skor, olasılık değil). Girdi eğitim
verisinin dışındaysa (ör. LTV > 97, nadir kombinasyon) ya da şok uygulandıysa uyarı döner. Model uygulama
açılışında bir kez yüklenir; `models/` yoksa endpoint 503 döner, diğerleri çalışır.

Özellik ve senaryo kodu kopyalanmaz; `prepare_data.eksikleri_isle`, `stres.makro_ozellikleri` ve
`stres.ay_ozellikleri` doğrudan kullanılır. Tutarlılık kontrolü (yerelde; veri gerektirir, çıktısı
commit edilmez):

```powershell
python src/model/tutarlilik_evaluate.py 20   # endpoint kod yolu vs stres.senaryo_calistir
```

> Araştırma prototipidir, kredi kararı değildir; model 2005–2012 kredileriyle eğitildi.

### Testler

```powershell
python -m pytest
```

Testler bellek içi SQLite ve sentetik veriyle çalışır; gerçek veri gerektirmez.

## Arayüz (React)

`frontend/` klasöründe Vite + React + TypeScript. Grafikler Recharts, ABD haritası react-simple-maps +
us-atlas (harita verisi npm paketinden, dış URL yok). Arayüz yalnızca API'nin toplulaştırılmış verisini
gösterir; tek (açık) tema, telefon genişliği desteklenir.

Gereken: Node.js (LTS) ve çalışan API (`docker compose up -d` ya da `uvicorn api.main:app`).

```powershell
cd frontend
npm install                 # sürümler package-lock.json'da sabit
npm run dev                 # http://localhost:5173
npm run build               # tip kontrolü + üretim derlemesi (dist/)
```

API adresi `VITE_API_URL` ortam değişkeninden okunur (varsayılan `http://localhost:8000`); değiştirmek için
`frontend/.env.example`'ı `frontend/.env.local` olarak kopyalayın. API'nin CORS ayarı `localhost:5173`'e
izin verir.

Sayfalar: **Genel bakış** (temel sayılar, model karşılaştırması), **Kuşaklar** (kuşak battı oranları,
en fazla 3 kuşağın birikimli eğrileri), **Eyalet haritası** (yıl seçici; yetersiz veri taralı),
**Senaryo analizi** (ızgaraya kilitli kaydırıcılar, baz senaryoyla karşılaştırma),
**Kredi değerlendirme** (form, 12/36/60. ay batma, 60 aylık eğriler, en etkili özellikler, uyarılar).

### Ekran görüntüleri (geliştirme aracı)

Playwright yalnızca geliştirme aracıdır; API imajına ve `requirements.txt`'ye girmez:

```powershell
pip install -r requirements-dev.txt
python -m playwright install chromium
python frontend/scripts/ekran_goruntusu.py CIKTI_DIZINI   # API ve npm run dev çalışıyor olmalı
```

Her sayfayı masaüstü/telefon genişliğinde, ayrıca "API kapalı" durumunu çeker ve
tarayıcı konsol hatalarını raporlar.

## Proje yapısı

- `src/data/` — veri hazırlama (Fannie Mae CSV → kredi-ay tablosu, FRED makro verisi)
- `src/model/` — modeller, kalibrasyon, değerlendirme, SHAP, stres testi
- `src/export/` — toplulaştırılmış sonuçları veritabanına yazan scriptler
- `api/` — FastAPI backend (`rest` → `service` → `integration` katmanları)
- `frontend/` — React arayüzü (Vite + TypeScript)
- `reports/` — toplulaştırılmış şekil ve tablolar
