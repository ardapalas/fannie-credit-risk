"""Risk notu (POST /loans/explain) iş kuralları. Bağımlılıksız: sabitler, referans hesabı, paket ve talimatlar.

LLM hiçbir sayıyı kendisi hesaplamaz: olasılık, referans, kat oranı ve karşılaştırma burada hesaplanır ve
Türkçe biçimlendirilmiş metin olarak verilir. Doğrulamada izin verilen sayılar bu metinlerden çıkarılır
(verification.allowed_numbers), yani pakette yazılmayan bir sayı metinde geçemez.

LLM'e giden: kullanıcının girdiği (sentetik) kredinin değerlendirme sonucu, ilk 5 SHAP etkeni (kod, ad,
değer, işaret; katkı SAYISI gitmez), senaryo varsayımları ve toplu referans değer.
Evaluate uyarıları pakete GİRMEZ: kullanıcı onları aynı sayfada değerlendirme sonucunda görüyor; serbest metindeki
uyarıyı doğrulamak ancak sezgisel olabilirdi (notlar.txt, 2026-12-21).
Fannie verisinden tekil kredi satırı GİTMEZ.
"""
import re
from dataclasses import dataclass

from api.domain import kredi as k
from api.domain.nesneler import KusakOzeti, VintageSerisi
from api.domain.verification import DECREASES, INCREASES, Factor, FactorClaim, NumberMention, allowed_numbers

TOP_K = 5                   # LLM'e verilen etken sayısı (enum)
COVERAGE_N = 3              # kapsama: ilk 3 etkenden kaçı anıldı
HORIZON = 36                # notun ufku (ay; stres ızgarasıyla aynı)
# Neden yaş 35 (36 değil): evaluate'te kredi değerlendirme ayında yaş 0'dan başlar ve t. ayın yaşı t-1'dir
# (stres.py: yas = X0 + (t-1)); egri'nin 36. ay birikimli değeri yaş 0..35'teki 36 aylık adımı kapsar.
# Vintage eğrisinde yaş a'daki birikimli değer yaş <= a olaylarını içerir; aynı 36 adım = yaş 35 noktası.
# Testle sabit: test_referans_yasi_35 ve test_egri_36_ay_yas_0_35.
REFERENCE_AGE = HORIZON - 1
REFERENCE_DEFINITION = "2005–2012 kuşaklarının ilk 36 aydaki ağırlıklı ortalama batma oranı"
# Kıyas cümlesindeki referans (tamlayan hâli; Python üretir, LLM aynen kopyalar, doğrulayıcı birebir arar)
REFERENCE_GENITIVE = "2005–2012 kuşaklarının ilk 36 aydaki ortalamasının"
DEFAULT_PROBABILITY_DECIMALS = 2    # ekrandaki batma kartıyla aynı (frontend bicim.ts: yuzde(o.batma, 2))
EARLY_DECIMALS = 1                  # ekrandaki erken kapanış notuyla aynı (yuzde(o.erken, 1))
REFERENCE_DECIMALS = 2              # %2,54: elle bölen okuyucu kat oranını tutarlı bulsun (kullanıcı kararı)
# Nedensellik ifadeleri (değerlendirme metriği causal_language; rozeti ETKİLEMEZ). Kök biçimler: Türkçe ekler
# sağda serbest ("yol açıyor", "kaynaklanıyor"). SHAP katkıları neden değildir; bu ifadeler notta olmamalı.
CAUSAL_PHRASES = (
    "yüzünden", "nedeniyle", "nedeni", "neden ol", "sebep", "sebeb", "dolayı",    # neden olur/oluyor; sebebiyle; dolayısıyla
    "yol aç", "sonucunda", "kaynaklan", "tetikl", "yarattığı", "sağladığı için",
)


class ReferenceUnavailable(Exception):
    """Veritabanında referans için vintage noktası yok (ör. test veritabanı); 503 döner."""
    code = "reference_unavailable"
    message = "Risk notu için referans değer veritabanında bulunamadı."


@dataclass(frozen=True)
class Reference:
    value: float                # oran (0-1)
    cohorts: int                # hesaba giren kuşak sayısı
    loans: int                  # ağırlık toplamı (kredi sayısı, %5 örneklem)
    definition: str = REFERENCE_DEFINITION


def weighted_reference(cohorts: list[KusakOzeti], series: list[VintageSerisi], age: int = REFERENCE_AGE) -> Reference:
    """Gerçekleşen batma eğrilerinin (seri 'gercek') yaş `age` noktasının kuşak kredi sayısıyla ağırlıklı
    ortalaması. Noktası olmayan (küçük hücre) kuşak hesaba girmez."""
    weights = {c.ceyrek: c.kredi_sayisi for c in cohorts}
    pairs = []
    for s in series:
        if s.olay != "batti" or s.seri != "gercek" or s.ceyrek not in weights:
            continue
        point = next((p.deger for p in s.noktalar if p.yas == age), None)
        if point is not None:
            pairs.append((point, weights[s.ceyrek]))
    total = sum(w for _, w in pairs)
    if not pairs or total <= 0:
        raise ReferenceUnavailable()
    return Reference(sum(v * w for v, w in pairs) / total, len(pairs), total)


# --- Türkçe biçimlendirme -------------------------------------------------------------------------

def _tr(x: float, decimals: int) -> str:
    return f"{x:,.{decimals}f}".replace(",", " ").replace(".", ",")


def format_percent(p: float, decimals: int = 1) -> str:
    """Oran (0-1) -> '%6,8' (decimals=1) / '%6,83' (decimals=2). Ekrandaki Intl biçimiyle aynı: sabit ondalık."""
    return "%" + _tr(100 * p, decimals)


def format_ratio(r: float) -> str:
    """Kat oranı -> '2,3' (0,1'in altında iki ondalık)."""
    return _tr(r, 2 if r < 0.1 else 1)


def comparison_sentence(ratio: float, reference: float, shocked: bool) -> str:
    """Kıyas cümlesinin TAMAMI Python'da kurulur; LLM aynen kopyalar, doğrulayıcı birebir arar (kiyas_gecti).
    Referans şoksuz tarihsel ortalama olduğundan şoklu senaryoda bu cümlede açıkça yazılır:
    'Bu oran, şoklu senaryoda, 2005–2012 kuşaklarının ilk 36 aydaki ortalamasının (%2,54) 20,7 katıdır.'"""
    scenario = "şoklu senaryoda, " if shocked else ""
    return (f"Bu oran, {scenario}{REFERENCE_GENITIVE} ({format_percent(reference, REFERENCE_DECIMALS)}) "
            f"{format_ratio(ratio)} katıdır.")


def is_shocked(assumptions: dict) -> bool:
    return any(assumptions[key] != 0 for key in ("issizlik_artis", "ev_fiyati_degisim", "faiz_degisim"))


def _signed(x: float, unit: str) -> str:
    return ("+" if x > 0 else "−" if x < 0 else "") + _tr(abs(x), 1).removesuffix(",0") + unit


def _house_price(pct: float) -> str:
    """-10 -> '%10 düşüş' (Türkçe yazım; sayı kontrolü işareti karşılaştırmaz)."""
    return "%" + _tr(abs(pct), 1).removesuffix(",0") + (" düşüş" if pct < 0 else " artış" if pct > 0 else "")


def turkish_value(text: str) -> str:
    """Evaluate'in etken değerindeki İngilizce ondalık ('0.5', '6.25') -> '0,5'. Evaluate yanıtı değişmez;
    yalnız LLM'e giden metin Türkçe biçime çevrilir. Sayı olmayan değerler ('CA (...)', 'evet') aynen kalır."""
    return text.replace(".", ",") if re.fullmatch(r"-?[\d ]+\.\d+", text) else text


def _no_parentheses(text: str) -> str:
    """'İşsizlik değişimi (başlangıçtan beri)' -> 'İşsizlik değişimi, başlangıçtan beri'."""
    return re.sub(r"\s*\(([^()]*)\)", r", \1", text).strip()


_CATEGORICAL = set(k.KATEGORI_SUTUNU.values())


def note_factor(code: str, name: str, value: str) -> tuple[str, str]:
    """Etkenin risk notu paketindeki adı ve değeri (evaluate yanıtı ve domain/kredi DEĞİŞMEZ).
    Amaç: LLM 'ad (değer)' yazınca çift parantez oluşmasın.
    - ad: parantezli açıklama virgüle döner ('Faiz farkı (kredi − piyasa)' -> 'Faiz farkı, kredi − piyasa');
    - kategorik değer: yalnız Türkçe etiket ('P (Satın alma)' -> 'Satın alma'; 'R (Perakende (banka))' ->
      'Perakende, banka'); etiketi olmayan kod aynen kalır ('FL');
    - sayısal değer: yalnız ondalık nokta virgüle döner (turkish_value; yuvarlama yok)."""
    if code in _CATEGORICAL:
        m = re.fullmatch(r"\S+ \((.+)\)", value)
        shown = _no_parentheses(m.group(1)) if m else value
    else:
        shown = turkish_value(value)
    return _no_parentheses(name), shown


def _direction_text(d: str | None) -> str:
    return {INCREASES: "riski artırıyor", DECREASES: "riski azaltıyor"}.get(d, "etkisiz")


# --- paket ----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Package:
    text: str                           # LLM'e giden kullanıcı mesajı
    top: list[Factor]                   # ilk TOP_K etken (SHAP sırasıyla)
    allowed: list[NumberMention]        # metinde geçebilecek sayılar
    probability: float                  # 36 ay birikimli batma
    ratio: float
    comparison: str                     # metinde birebir geçmesi gereken kıyas cümlesi
    labels: dict[str, str]              # kod -> note_factor biçimi 'Ad (değer)' (factor_values_written)


def build_package(evaluation: dict, reference: Reference) -> Package:
    """evaluation: DegerlendirmeServisi.degerlendir() çıktısı (POST /loans/evaluate yanıtıyla aynı sözlük)."""
    point = next(o for o in evaluation["egri"] if o["ay"] == HORIZON)
    probability, early = point["batma"], point["erken"]
    ratio = probability / reference.value
    a, v = evaluation["aciklama"], evaluation["varsayimlar"]
    shocked = is_shocked(v)
    sentence = comparison_sentence(ratio, reference.value, shocked)
    raw = a["etkenler"][:TOP_K]
    top = [Factor(e["ozellik"], e["ad"], e["katki"]) for e in raw]

    shown = [note_factor(e["ozellik"], e["ad"], e["deger"]) for e in raw]
    labels = {f.code: f"{name} ({value})" for f, (name, value) in zip(top, shown)}

    lines = [
        "KREDİ (kullanıcının girdiği varsayımsal kredi; gerçek bir kayıt değil)",
        f"- Değerlendirme ayı: {v['degerlendirme_ay']} (kredi bu ayda verilmiş sayılır; makro koşullar bu ayda sabit)",
        f"- Senaryo şokları (ilk {v['gecis_ay']} ayda doğrusal): eyalet işsizliği "
        f"{_signed(v['issizlik_artis'], ' puan')}, ev fiyatı {_house_price(v['ev_fiyati_degisim'])}, "
        f"piyasa faizi {_signed(v['faiz_degisim'], ' puan')}",
        "",
        f"SONUÇ ({HORIZON} ay birikimli)",
        f"- {HORIZON} ay içinde batma olasılığı: {format_percent(probability, DEFAULT_PROBABILITY_DECIMALS)}",
        f"- {HORIZON} ay içinde erken kapanış olasılığı: {format_percent(early, EARLY_DECIMALS)}",
        f"- Referans: {reference.definition} (şoksuz, gerçekleşen)",
        f"- KIYAS CÜMLESİ (batma olasılığını yazdığın cümleden hemen sonra, tek harf değiştirmeden kopyala): "
        f"{sentence}",
        "",
        f"ETKENLER (model açısından; {a['ay']}. aydaki SHAP katkısına göre, en etkiliden başlayarak; "
        f"{HORIZON} aylık olasılık değil, tek bir aya ait açıklama)",
        # Numaralandırılmaz: sıra numaraları izin verilen sayılara girip "ilk 3 etken" gibi ifadeleri geçirirdi.
        *[f"- kod={f.code} | ad={name} | değer={value} | {_direction_text(f.direction)}"
          for f, (name, value) in zip(top, shown)],
    ]
    text = "\n".join(lines)
    return Package(text, top, allowed_numbers([text]), probability, ratio, sentence, labels)


# --- değerlendirme metrikleri (5. adımdaki betik; yanıt ve rozet bunları KULLANMAZ) ------------------

def _fold(text: str) -> str:
    """Türkçe küçük harf + boşluk normalleştirme ('İ'->'i', 'I'->'ı')."""
    return " ".join(text.replace("I", "ı").replace("İ", "i").lower().split())


def causal_language(text: str) -> tuple[str, ...]:
    """Metinde geçen nedensellik ifadeleri (CAUSAL_PHRASES; kelime başında, büyük/küçük harf duyarsız).
    Boş tuple = nedensellik dili yok."""
    folded = _fold(text)
    return tuple(p for p in CAUSAL_PHRASES if re.search(r"(?<!\w)" + re.escape(_fold(p)), folded))


def factor_values_written(text: str, claims: list[FactorClaim], package: Package) -> tuple[str, ...]:
    """Anılan her etkenin note_factor biçimi ('Güncel LTV (105,56)') metinde birebir geçiyor mu.
    Döner: biçimi geçmeyen etken kodları (boş = hepsi yazılmış). Yalnız büyük/küçük harf ve boşluk farkı
    tolere edilir (cümle ortasında 'güncel LTV (105,56)'); ad, değer ve parantez aynı olmalı.
    İlk 5 dışındaki kodlar (etiketi yok) burada sayılmaz; onları etken kontrolü yakalar."""
    folded = _fold(text)
    missing = []
    for code in dict.fromkeys(c.code for c in claims):
        label = package.labels.get(code)
        if label is not None and _fold(label) not in folded:
            missing.append(code)
    return tuple(missing)


# --- talimatlar -----------------------------------------------------------------------------------

_RULES = f"""Sen bir konut kredisi risk analizi arayüzünde, kredi analistinin okuyacağı kısa Türkçe risk notunu yazan asistansın.
Kurallar:
- 3-5 cümle, düz metin (madde işareti ve başlık yok).
- Sayıları YALNIZCA verilen paketten, yazıldıkları biçimde (ör. %6,83; 2,3 katı) aynen kullan. Hesap yapma,
  yeni sayı üretme, yeniden yuvarlama yapma. Etken sayısı, sıra numarası gibi pakette olmayan sayılar yazma.
- 36 ay batma olasılığını yazdığın cümleden hemen sonra "KIYAS CÜMLESİ"ni tek harf değiştirmeden, AYNEN ve ayrı
  bir cümle olarak kopyala (birebir kontrol edilir). Referansı ve kat oranını başka bir yerde yeniden ifade etme.
- {HORIZON} ay içinde erken kapanış olasılığını, paketteki biçimiyle aynen (ör. %31,2), bir cümleyle an.
- Andığın HER etkeni paketteki adı ve değeriyle birlikte, değeri adından sonra parantez içinde yaz; değeri
  değiştirme (ör. "Güncel LTV (105,56)", "İşsizlik değişimi, başlangıçtan beri (0)", "Kredi amacı (Satın alma)").
- Etkenleri "model açısından riski en çok artıran / azaltan etkenler" diye anlat. "neden", "sebep",
  "yol açıyor", "sonucunda" gibi nedensellik ifadeleri KULLANMA: bunlar modelin katkılarıdır, nedenler değil.
- Etkenlerin {{aciklama_ayi}}. aydaki model katkısına, olasılığın {HORIZON} ay birikimli olduğuna dikkat et;
  ikisini karıştırma (etkenler {HORIZON} aylık olasılığı "açıklamaz").
- Listedeki ilk {COVERAGE_N} etkeni mutlaka an; listede olmayan bir etkenden söz etme. Yönü pakette yazıldığı gibi ver.
- Tavsiye veya kredi kararı verme (onay/ret yok); bu bir araştırma prototipidir."""

CONSTRAINED_INSTRUCTIONS = _RULES + """
Çıktı: 'metin' alanına notu yaz; 'etkenler' alanında metinde andığın HER etkeni kodu (ozellik_kodu) ve
yönüyle (artiriyor / azaltiyor) listele."""

UNCONSTRAINED_INSTRUCTIONS = _RULES + """
Çıktı: yalnızca notun metni."""


def instructions(constrained: bool, explanation_month: int) -> str:
    base = CONSTRAINED_INSTRUCTIONS if constrained else UNCONSTRAINED_INSTRUCTIONS
    return base.replace("{aciklama_ayi}", str(explanation_month))
