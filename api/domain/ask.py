"""Doğal dil soru-cevap (POST /ask) için iş kuralları. Bağımlılıksız: sadece sabitler ve şemalar.

Akış: LLM önce soruyu 4 kategoriden birine koyar. Yalnızca DATA kategorisinde araç çağırır ve
cevabı araç sonuçlarından yazar; diğer 3 kategoride LLM metin YAZMAZ, aşağıdaki sabit mesaj döner.
Sayıları her zaman araçlar (veritabanı) üretir, LLM değil.
"""
from enum import Enum

from api.domain import izgara
from api.domain.kredi import EYALETLER


class Category(str, Enum):
    data = "data"              # toplulaştırılmış veriden cevaplanabilir -> araçlar
    loan = "loan"              # tek bir kredi hakkında -> Kredi Değerlendirme sayfasına yönlendir
    off_topic = "off_topic"    # proje ile ilgisiz -> kibar ret
    no_data = "no_data"        # konu ilgili ama veri elimizde yok


LOAN_LINK = "/kredi"

MESSAGES = {
    Category.loan: ("Tek bir kredinin batma ve erken kapanış olasılığını Kredi Değerlendirme sayfasından "
                    "hesaplayabilirsiniz. Bu kutu yalnızca toplulaştırılmış portföy verisi hakkındaki "
                    "soruları cevaplar."),
    Category.off_topic: ("Bu soru bu projenin konusu dışında kalıyor. Fannie Mae konut kredilerinin batma ve "
                         "erken kapanış oranları, eyalet ve kuşak karşılaştırmaları, model sonuçları ya da stres "
                         "senaryoları hakkında sorabilirsiniz."),
    Category.no_data: "Üzgünüz, bu bilgi elimizde mevcut değil.",
}

# Modelin "araç sonuçlarında cevap yok" demek için yazacağı tek kelime (serbest metin yerine).
NO_DATA_TOKEN = "NO_DATA"

MAX_QUESTION_CHARS = 500
MAX_HISTORY_MESSAGES = 6       # LLM'e giden önceki sohbet mesajları (son 3 soru-cevap)
MAX_TOOL_ROUNDS = 4            # araç döngüsü tur sınırı; aşılırsa no_data
MAX_SOURCE_ROWS = 50           # arayüze "kullanılan veri" olarak dönen satır sınırı (araç başına)
MAX_MACRO_MONTHS = 120

FIRST_QUARTER, LAST_QUARTER = "2005Q1", "2012Q4"
FIRST_YEAR, LAST_YEAR = 2005, 2012
FIRST_MACRO_MONTH, LAST_MACRO_MONTH = "2004-01", "2020-12"

# Sınıflandırıcıya verinin kapsamı anlatılır: neyin "data", neyin "no_data" olduğuna buna göre karar verir.
DATA_SCOPE = f"""Elimizdeki veri (hepsi toplulaştırılmış; tekil kredi yok):
- Kuşak özetleri: {FIRST_QUARTER}-{LAST_QUARTER} arası her çeyrekte verilen kredilerin sayısı ve gözlem sonuna
  (Şubat 2020) kadar batma, erken kapanış ve hâlâ açık oranları (Fannie Mae, kredilerin %5 örneklemi).
- Eyalet x yıl: {FIRST_YEAR}-{LAST_YEAR} arası verilen kredilerin eyalete göre sayısı ve batma oranı
  (30'dan az kredi olan hücreler gizli).
- Vintage eğrileri: her kuşak için kredi yaşına göre birikimli batma / erken kapanış oranı; gerçekleşen ve
  (2009-2012 kuşakları için) kalibre LightGBM tahmini.
- Model metrikleri: lojistik regresyon, LightGBM, sinir ağı; doğrulama (2009) ve test (2010-2012); AUC, Gini,
  log loss, tahmin/gerçek oranı, batma yakalama oranları; kalibrasyon öncesi/sonrası.
- Stres senaryoları: Ocak 2010 portföyü, 36 ay; işsizlik artışı {izgara.ISSIZLIK[0]:g}-{izgara.ISSIZLIK[-1]:g}
  puan, ev fiyatı değişimi %{izgara.EV_FIYATI[0]:g}-%{izgara.EV_FIYATI[-1]:g}, faiz değişimi
  {izgara.FAIZ[0]:g}-+{izgara.FAIZ[-1]:g} puan; aylık birikimli batma ve erken kapanış.
- Makro seriler: {FIRST_MACRO_MONTH}-{LAST_MACRO_MONTH} aylık eyalet işsizliği, eyalet ev fiyat endeksi, 30 yıllık
  ipotek faizi, ABD işsizliği."""

CLASSIFY_INSTRUCTIONS = f"""Sen bir konut kredisi risk analizi arayüzündeki soru sınıflandırıcısın.
Kullanıcının son sorusunu (gerekirse önceki mesajlara bakarak) tam olarak bir kategoriye koy:
- data: soru aşağıdaki verilerle cevaplanabilir.
- loan: soru tek bir kredi, kişinin kendi kredisi veya belirli borçlu özellikleriyle (kredi skoru, LTV, gelir vb.)
  bir kredinin ne olacağı hakkında.
- off_topic: soru konut kredisi riski, bu veri veya bu proje ile ilgisiz.
- no_data: konu ilgili ama aşağıdaki veride yok (ör. {LAST_QUARTER} sonrası kuşaklar, faiz/skor bazında kırılım,
  başka ülkeler, gelecek tahmini, tekil kredi kayıtları).

{DATA_SCOPE}"""

ANSWER_INSTRUCTIONS = f"""Sen bir konut kredisi risk analizi arayüzünde soruları cevaplayan asistansın.
Kurallar:
- Sayıları YALNIZCA araç sonuçlarından al; hesap yapman gerekirse (fark, oran) basit tut ve nasıl yaptığını söyle.
- Gerekli veriyi almak için araçları çağır. Araç sonuçları soruyu cevaplamıyorsa, bir araç hata dönerse
  ve düzeltemiyorsan veya veri gizliyse, sadece {NO_DATA_TOKEN} yaz.
- Oranları yüzde olarak, bir ondalıkla yaz (0.1634 -> %16,3). Türkçe, kısa (en fazla 4 cümle) cevap ver.
- Stres senaryosunda istenen değer ızgaraya yuvarlandıysa kullanılan değeri belirt.
- Tavsiye verme; bu bir araştırma prototipidir, kredi kararı değildir.

{DATA_SCOPE}"""


def _nullable(tip: str, **ek) -> dict:
    return {"type": [tip, "null"], **ek}


def _tool(name: str, description: str, properties: dict) -> dict:
    """OpenAI strict function şeması: her alan required, ek alan yok (isteğe bağlılar null alabilir)."""
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "properties": properties, "required": list(properties),
                           "additionalProperties": False}}


_QUARTER = {"type": "string", "description": f"Çeyrek, YYYYQn biçiminde ({FIRST_QUARTER}-{LAST_QUARTER})"}

TOOLS = [
    _tool("cohort_summary", "Kuşak (kredinin verildiği çeyrek) bazında kredi sayısı ve gözlem sonuna kadar batma, "
          "erken kapanış ve açık kalma oranları. quarter null ise tüm çeyrekler.",
          {"quarter": _nullable("string", description=_QUARTER["description"])}),
    _tool("state_summary", "Eyalet x kredinin verildiği yıl: kredi sayısı ve batma oranı. En az biri dolu olmalı.",
          {"state": _nullable("string", description="İki harfli eyalet kodu (ör. FL)"),
           "year": _nullable("integer", description=f"{FIRST_YEAR}-{LAST_YEAR}")}),
    _tool("vintage_curve", "Bir kuşağın yaşa göre birikimli batma veya erken kapanış eğrisi (12 ayda bir nokta).",
          {"quarter": _QUARTER,
           "event": {"type": "string", "enum": ["batti", "erken_kapatti"]},
           "series": _nullable("string", enum=["gercek", "lgbm", None],
                               description="gercek: gerçekleşen; lgbm: model tahmini; null: ikisi de")}),
    _tool("model_metrics", "Üç modelin metrikleri (kalibrasyon öncesi 'once' / sonrası 'sonra').",
          {"split": _nullable("string", enum=["dogrulama", "test", None],
                              description="dogrulama: 2009, test: 2010-2012; null: ikisi de")}),
    _tool("stress_scenario", "Ocak 2010 portföyü için önceden hesaplanmış stres senaryosu; 36 ay birikimli batma ve "
          "erken kapanış (12 ayda bir nokta). Değerler en yakın ızgara noktasına yuvarlanır.",
          {"unemployment": {"type": "number", "description": "İşsizlik artışı (puan), 0-6"},
           "house_price": {"type": "number", "description": "Ev fiyatı değişimi (yüzde), -30 ile 0 arası"},
           "rate": {"type": "number", "description": "30 yıllık faiz değişimi (puan), -1 ile +1 arası"}}),
    _tool("macro_series", "Bir eyaletin aylık makro serileri: eyalet işsizliği (%), eyalet ev fiyat endeksi, "
          "30 yıllık ipotek faizi (%), ABD işsizliği (%).",
          {"state": {"type": "string", "description": "İki harfli eyalet kodu"},
           "start": {"type": "string", "description": f"YYYY-MM ({FIRST_MACRO_MONTH}-{LAST_MACRO_MONTH})"},
           "end": {"type": "string", "description": f"YYYY-MM, en fazla {MAX_MACRO_MONTHS} ay"}}),
]

STATES = frozenset(EYALETLER)


class LlmError(Exception):
    """LLM'e ulaşılamadığında; rest katmanı status + code ile HTTP hatasına çevirir (arayüzde ErrorPopup)."""
    status = 503
    code = "llm_error"
    message = "Soru-cevap servisi şu an kullanılamıyor."


class LlmNotConfigured(LlmError):
    code = "llm_not_configured"
    message = "Sunucuda OPENAI_API_KEY tanımlı olmadığı için soru-cevap servisi çalışmıyor."


class LlmAuthFailed(LlmError):
    code = "llm_auth_failed"
    message = "OpenAI, sunucudaki OPENAI_API_KEY anahtarını kabul etmedi."


class LlmUnreachable(LlmError):
    code = "llm_unreachable"
    message = "Soru-cevap servisine (OpenAI) ulaşılamıyor; bağlantıyı kontrol edip tekrar deneyin."


class LlmRateLimited(LlmError):
    status = 429
    code = "llm_rate_limited"
    message = "Çok fazla istek gönderildi; biraz bekleyip tekrar deneyin."
