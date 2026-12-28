"""Kredi degerlendirme endpoint'leri. INCE: dogrular, servisi cagirir, hatalari HTTP koduna cevirir."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from api.domain import kredi as k
from api.domain.explain import ReferenceUnavailable
from api.domain.llm import LlmError
from api.schemas.explain import ExplainResponse
from api.schemas.kredi import DegerlendirmeSonucu, KrediGirdisi, SecenekYaniti
from api.service.bagimliliklar import degerlendirme_servisi, explain_service
from api.service.explain_service import ExplainService
from api.service.kredi_servisi import DegerlendirmeServisi, GecersizGirdi, ModelYuklenmedi

router = APIRouter(prefix="/loans", tags=["kredi değerlendirme"])

ORNEK_KREDI = {  # TIPIK degerler (gercek bir kredi degil)
    "kredi_skoru": 740, "ortak_borclu_skoru": 750, "borclu_sayisi": 2, "borc_gelir": 35, "ilk_ev": "N",
    "faiz": 3.75, "tutar": 250000, "vade": 360, "ltv": 80, "cltv": 80, "kredi_amaci": "P", "kanal": "R",
    "mi_yuzdesi": 0, "mi_tipi": "yok", "eyalet": "TX", "konut_tipi": "SF", "oturma_durumu": "P",
    "degerlendirme_ay": "2020-02", "issizlik_artis": 0, "ev_fiyati_degisim": 0, "faiz_degisim": 0,
}


@router.post("/evaluate", response_model=DegerlendirmeSonucu, response_model_by_alias=True,
             summary="Bir kredinin 60 aylık batma ve erken kapanış olasılıkları",
             description="Dondurulmuş kalibre LightGBM (model-v1). Kredi değerlendirme ayında verilmiş sayılır; makro "
                         "koşullar o ayın seviyesinde sabit, şoklar 12 ayda doğrusal. Yarışan risk zinciri: "
                         "S(t) = Π(1 − q_batma − q_erken). Açıklama: 24. ayda batma sınıfı için LightGBM pred_contrib "
                         "(ham skor). " + k.PROTOTIP_NOTU,
             responses={422: {"description": "Geçersiz girdi"}, 503: {"description": "Model yüklenmedi"}})
def evaluate(girdi: KrediGirdisi, servis: Annotated[DegerlendirmeServisi, Depends(degerlendirme_servisi)]):
    try:
        return servis.degerlendir(girdi.model_dump())
    except GecersizGirdi as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except ModelYuklenmedi as e:
        raise HTTPException(status_code=503, detail=str(e)) from e


def _sema_araliklari() -> dict[str, dict[str, float]]:
    """Kabul edilen aralik semadan okunur (tek kaynak: KrediGirdisi)."""
    araliklar = {}
    for ad, p in KrediGirdisi.model_json_schema()["properties"].items():
        secenek = next((s for s in p.get("anyOf", [p]) if "minimum" in s), None)
        if secenek:
            araliklar[ad] = {"en_az": secenek["minimum"], "en_cok": secenek["maximum"]}
    return araliklar


@router.get("/options", response_model=SecenekYaniti, response_model_by_alias=True,
            summary="Değerlendirme formu için geçerli kodlar, aralıklar, kombinasyonlar ve örnek kredi")
def options(servis: Annotated[DegerlendirmeServisi, Depends(degerlendirme_servisi)]):
    ilk, son = servis.makro_aylari()
    egitim = {alan: {"p01": a.p01, "p99": a.p99}
              for alan, (ozellik, _) in k.ARALIK_ALANI.items() if (a := servis.araliklar().get(ozellik))}
    return {
        "kodlar": {alan: [{"kod": kod, "ad": ad} for kod, ad in kodlar.items()] for alan, kodlar in k.KODLAR.items()},
        "eyaletler": k.EYALETLER,
        "araliklar": _sema_araliklari(),
        "egitim_araliklari": egitim,
        "kombinasyonlar": [{"konut_tipi": konut, "oturma_durumu": oturma, "kredi_amaci": amac}
                           for konut, oturma, amac in servis.kombinasyonlar()],
        "makro_aylar": {"ilk": ilk, "son": son, "varsayilan": k.EGITIM_DONEMI[1]},
        "ornek_kredi": ORNEK_KREDI,
        "not": k.PROTOTIP_NOTU,
    }


_ERROR_SCHEMA = {"content": {"application/json": {"example": {
    "detail": {"code": "llm_not_configured", "message": "Sunucuda OPENAI_API_KEY tanımlı değil."}}}}}


@router.post("/explain", response_model=ExplainResponse,
             summary="Kredi için LLM ile kısa risk notu (sayılar ve etkenler otomatik doğrulanır)",
             description="İstek gövdesi POST /loans/evaluate ile aynı. Kredi aynı servisle değerlendirilir; LLM'e "
                         "yalnızca bu kredinin sonucu, ilk 5 SHAP etkeni (24. ay, işaretiyle), senaryo ve toplu "
                         "referans (2005–2012 kuşaklarının ilk 36 aydaki ağırlıklı ortalama batma oranı) gider. "
                         "Tüm sayılar Python'da hesaplanır. Metindeki her sayı ve etken doğrulanır; doğrulama "
                         "başarısızsa metin yine döner, 'dogrulama' bunu gösterir. Kredi ve not saklanmaz. "
                         + k.PROTOTIP_NOTU,
             responses={422: {"description": "Geçersiz girdi"},
                        429: {"description": "Hız sınırı (llm_rate_limited)", **_ERROR_SCHEMA},
                        502: {"description": "LLM kullanılabilir cevap vermedi (llm_no_answer)", **_ERROR_SCHEMA},
                        503: {"description": "Model yüklenmedi, referans yok (reference_unavailable) veya LLM "
                                             "kullanılamıyor (llm_not_configured / llm_auth_failed / "
                                             "llm_unreachable / llm_error)", **_ERROR_SCHEMA}})
def explain(girdi: KrediGirdisi, servis: Annotated[ExplainService, Depends(explain_service)]):
    try:
        r = servis.explain(girdi.model_dump())
    except GecersizGirdi as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except ModelYuklenmedi as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except ReferenceUnavailable as e:
        raise HTTPException(status_code=503, detail={"code": e.code, "message": e.message}) from e
    except LlmError as e:
        raise HTTPException(status_code=e.status, detail={"code": e.code, "message": e.message}) from e
    v = r.verification
    return {"metin": r.text,
            "etkenler": [{"ozellik_kodu": c.code, "yon": c.direction} for c in r.claims],
            "dogrulama": {"sayilar_gecti": v.numbers.passed, "etkenler_gecti": v.factors.passed,
                          "kapsama": v.coverage, "kiyas_gecti": v.phrases_passed, "hatalar": list(v.errors)}}
