"""FastAPI uygulamasi.

Calistirma (proje kok dizininden):
    uvicorn api.main:app --reload
Swagger: http://localhost:8000/docs
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.config import ayarlari_al
from api.rest import ask, kredi, okuma

log = logging.getLogger("uvicorn.error")

ACIKLAMA = """
Fannie Mae konut kredisi risk modeli (bitirme projesi) için API.

* Okuma endpoint'leri yalnızca **toplulaştırılmış** veri sunar; kredi bazında kayıt yoktur (Fannie Mae
  lisansı). 30'dan az kredi içeren hücreler gizlenir.
* Modeller dondurulmuştur (**model-v1**): kalibre LightGBM, yarışan riskler (batma / erken kapanış).
* Stres senaryoları önceden hesaplanmış bir ızgaradan okunur; `POST /loans/evaluate` tek bir krediyi canlı
  hesaplar (kredi saklanmaz).
* Araştırma prototipidir, kredi kararı değildir.
"""


def _modeli_yukle():
    """Dondurulmus modeli BIR KEZ yukler; models/ yoksa None (okuma endpoint'leri calismaya devam eder)."""
    from api.domain import kredi as k
    from api.integration.model.kredi_modeli import KrediModeli

    dizin = ayarlari_al().model_dizini
    if not (dizin / "lgbm.joblib").exists():
        log.warning("model bulunamadi (%s): POST /loans/evaluate 503 donecek", dizin)
        return None
    model = KrediModeli(dizin)
    beklenen = {s: sorted(k.KODLAR[a]) if a != "eyalet" else sorted(k.EYALETLER) for a, s in k.KATEGORI_SUTUNU.items()}
    gercek = {s: sorted(v) for s, v in model.kategori_kodlari().items() if s in beklenen}
    if beklenen != gercek:  # domain'deki kod listeleri modelle uyusmuyorsa hemen dur
        raise RuntimeError(f"kategori kodlari modelle uyusmuyor: {beklenen} != {gercek}")
    log.info("kredi modeli yuklendi: %s", dizin)
    return model


def _build_llm_client():
    """OpenAI istemcisini BIR KEZ kurar; anahtar yoksa None (/ask ve /loans/explain 503 doner, digerleri calisir)."""
    ayarlar = ayarlari_al()
    if not ayarlar.openai_api_key:
        log.warning("OPENAI_API_KEY tanimli degil: POST /ask ve POST /loans/explain 503 donecek")
        return None
    from api.integration.llm.client import OpenAiClient
    return OpenAiClient(ayarlar.openai_api_key, ayarlar.llm_model, ayarlar.llm_timeout)


@asynccontextmanager
async def omur(uygulama: FastAPI):
    uygulama.state.kredi_modeli = _modeli_yukle()
    uygulama.state.llm_client = _build_llm_client()
    yield


app = FastAPI(title="Kredi Riski API", version="model-v1", description=ACIKLAMA, lifespan=omur)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ayarlari_al().cors_origins,     # React gelistirme sunucusu (localhost)
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
app.include_router(okuma.router)
app.include_router(kredi.router)
app.include_router(ask.router)
