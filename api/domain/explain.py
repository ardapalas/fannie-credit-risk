"""Risk notu (POST /loans/explain) iş kuralları. Bağımlılıksız: sabitler, referans hesabı, paket ve talimatlar.

LLM hiçbir sayıyı kendisi hesaplamaz: olasılık, referans, kat oranı ve karşılaştırma burada hesaplanır ve
Türkçe biçimlendirilmiş metin olarak verilir. Doğrulamada izin verilen sayılar bu metinlerden çıkarılır
(verification.allowed_numbers), yani pakette yazılmayan bir sayı metinde geçemez.

LLM'e giden: kullanıcının girdiği (sentetik) kredinin değerlendirme sonucu, ilk 5 SHAP etkeni (kod, ad,
değer, işaret; katkı SAYISI gitmez), senaryo varsayımları, uyarılar ve toplu referans değer.
Fannie verisinden tekil kredi satırı GİTMEZ.
"""
import re
from dataclasses import dataclass

from api.domain.nesneler import KusakOzeti, VintageSerisi
from api.domain.verification import DECREASES, INCREASES, Factor, NumberMention, allowed_numbers

TOP_K = 5                   # LLM'e verilen etken sayısı (enum)
COVERAGE_N = 3              # kapsama: ilk 3 etkenden kaçı anıldı
HORIZON = 36                # notun ufku (ay; stres ızgarasıyla aynı)
# Evaluate'te kredi T ayında yaş 0'dan başlar; t. ay yaş t-1'dir -> 36. ay birikimli = yaş 0..35.
# Vintage eğrisinde yaş a'daki değer yaş <= a olaylarını içerir -> referans yaş 35 noktasıdır.
REFERENCE_AGE = HORIZON - 1
REFERENCE_DEFINITION = "2005–2012 kuşaklarının ilk 36 aydaki ağırlıklı ortalama batma oranı"
NEAR_BAND = 0.10            # kat oranı 0,9-1,1 arasında: "referansa yakın"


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


def format_percent(p: float) -> str:
    """Oran (0-1) -> '%6,8'. %1'in altında iki ondalık ('%0,42'), böylece küçük olasılıklar 0'a yuvarlanmaz."""
    return "%" + _tr(100 * p, 2 if 100 * p < 1 else 1)


def format_ratio(r: float) -> str:
    """Kat oranı -> '2,3' (0,1'in altında iki ondalık)."""
    return _tr(r, 2 if r < 0.1 else 1)


def comparison(ratio: float) -> str:
    if ratio > 1 + NEAR_BAND:
        return "referansın üzerinde"
    if ratio < 1 - NEAR_BAND:
        return "referansın altında"
    return "referansa yakın"


def _signed(x: float, unit: str) -> str:
    return ("+" if x > 0 else "−" if x < 0 else "") + _tr(abs(x), 1).removesuffix(",0") + unit


def _house_price(pct: float) -> str:
    """-10 -> '%10 düşüş' (Türkçe yazım; sayı kontrolü işareti karşılaştırmaz)."""
    return "%" + _tr(abs(pct), 1).removesuffix(",0") + (" düşüş" if pct < 0 else " artış" if pct > 0 else "")


def turkish_value(text: str) -> str:
    """Evaluate'in etken değerindeki İngilizce ondalık ('0.5', '6.25') -> '0,5'. Evaluate yanıtı değişmez;
    yalnız LLM'e giden metin Türkçe biçime çevrilir. Sayı olmayan değerler ('CA (...)', 'evet') aynen kalır."""
    return text.replace(".", ",") if re.fullmatch(r"-?[\d ]+\.\d+", text) else text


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


def build_package(evaluation: dict, reference: Reference) -> Package:
    """evaluation: DegerlendirmeServisi.degerlendir() çıktısı (POST /loans/evaluate yanıtıyla aynı sözlük)."""
    point = next(o for o in evaluation["egri"] if o["ay"] == HORIZON)
    probability, early = point["batma"], point["erken"]
    ratio = probability / reference.value
    a, v = evaluation["aciklama"], evaluation["varsayimlar"]
    raw = a["etkenler"][:TOP_K]
    top = [Factor(e["ozellik"], e["ad"], e["katki"]) for e in raw]

    lines = [
        "KREDİ (kullanıcının girdiği varsayımsal kredi; gerçek bir kayıt değil)",
        f"- Değerlendirme ayı: {v['degerlendirme_ay']} (kredi bu ayda verilmiş sayılır; makro koşullar bu ayda sabit)",
        f"- Senaryo şokları (ilk {v['gecis_ay']} ayda doğrusal): eyalet işsizliği "
        f"{_signed(v['issizlik_artis'], ' puan')}, ev fiyatı {_house_price(v['ev_fiyati_degisim'])}, "
        f"piyasa faizi {_signed(v['faiz_degisim'], ' puan')}",
        "",
        f"SONUÇ ({HORIZON} ay birikimli)",
        f"- {HORIZON} ay içinde batma olasılığı: {format_percent(probability)}",
        f"- {HORIZON} ay içinde erken kapanış olasılığı: {format_percent(early)}",
        f"- Referans ({reference.definition}): {format_percent(reference.value)}",
        f"- Kat oranı: kredinin batma olasılığı referansın {format_ratio(ratio)} katı ({comparison(ratio)})",
        "",
        f"ETKENLER (model açısından; {a['ay']}. aydaki SHAP katkısına göre, en etkiliden başlayarak; "
        f"{HORIZON} aylık olasılık değil, tek bir aya ait açıklama)",
        # Numaralandırılmaz: sıra numaraları izin verilen sayılara girip "ilk 3 etken" gibi ifadeleri geçirirdi.
        *[f"- kod={f.code} | ad={f.name} | değer={turkish_value(e['deger'])} | {_direction_text(f.direction)}"
          for f, e in zip(top, raw)],
    ]
    if evaluation["uyarilar"]:
        lines += ["", "UYARILAR", *[f"- {u}" for u in evaluation["uyarilar"]]]
    text = "\n".join(lines)
    return Package(text, top, allowed_numbers([text]), probability, ratio)


# --- talimatlar -----------------------------------------------------------------------------------

_RULES = f"""Sen bir konut kredisi risk analizi arayüzünde, kredi analistinin okuyacağı kısa Türkçe risk notunu yazan asistansın.
Kurallar:
- 3-5 cümle, düz metin (madde işareti ve başlık yok).
- Sayıları YALNIZCA verilen paketten, yazıldıkları biçimde (ör. %6,8; 2,3 katı) aynen kullan. Hesap yapma,
  yeni sayı üretme, yeniden yuvarlama yapma. Etken sayısı, sıra numarası gibi pakette olmayan sayılar yazma.
- Olasılığı ve referansı karşılaştır; referansı tanımıyla bir kez an.
- Etkenleri "model açısından riski en çok artıran / azaltan etkenler" diye anlat. "neden", "sebep",
  "yol açıyor", "sonucunda" gibi nedensellik ifadeleri KULLANMA: bunlar modelin katkılarıdır, nedenler değil.
- Etkenlerin {{aciklama_ayi}}. aydaki model katkısına, olasılığın {HORIZON} ay birikimli olduğuna dikkat et;
  ikisini karıştırma (etkenler {HORIZON} aylık olasılığı "açıklamaz").
- Listedeki ilk {COVERAGE_N} etkeni mutlaka an; listede olmayan bir etkenden söz etme. Yönü pakette yazıldığı gibi ver.
- Uyarı varsa kısaca belirt. Tavsiye veya kredi kararı verme (onay/ret yok); bu bir araştırma prototipidir."""

CONSTRAINED_INSTRUCTIONS = _RULES + """
Çıktı: 'metin' alanına notu yaz; 'etkenler' alanında metinde andığın HER etkeni kodu (ozellik_kodu) ve
yönüyle (artiriyor / azaltiyor) listele."""

UNCONSTRAINED_INSTRUCTIONS = _RULES + """
Çıktı: yalnızca notun metni."""


def instructions(constrained: bool, explanation_month: int) -> str:
    base = CONSTRAINED_INSTRUCTIONS if constrained else UNCONSTRAINED_INSTRUCTIONS
    return base.replace("{aciklama_ayi}", str(explanation_month))
