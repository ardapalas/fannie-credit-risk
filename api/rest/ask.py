"""Doğal dil soru-cevap endpoint'i. İNCE: servisi çağırır, LLM hatalarını HTTP koduna çevirir."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from api.domain.ask import LlmError
from api.schemas.ask import AskRequest, AskResponse
from api.service.ask_service import AskService
from api.service.bagimliliklar import ask_service

router = APIRouter(tags=["soru-cevap"])

_ERROR_SCHEMA = {"content": {"application/json": {"example": {
    "detail": {"code": "llm_not_configured", "message": "Soru-cevap servisi yapılandırılmamış."}}}}}


@router.post("/ask", response_model=AskResponse,
             summary="Toplulaştırılmış veri hakkında doğal dil sorusu",
             description="LLM soruyu sınıflandırır: data (araçlarla veritabanından cevaplanır), loan (Kredi "
                         "Değerlendirme sayfasına yönlendirme), off_topic, no_data. Sayılar her zaman "
                         "veritabanından gelir; soru saklanmaz.",
             responses={429: {"description": "Hız sınırı (llm_rate_limited)", **_ERROR_SCHEMA},
                        503: {"description": "LLM kullanılamıyor: llm_not_configured / llm_auth_failed / "
                                             "llm_unreachable / llm_error", **_ERROR_SCHEMA}})
def ask(request: AskRequest, service: Annotated[AskService, Depends(ask_service)]):
    try:
        result = service.ask(request.question, [m.model_dump() for m in request.history])
    except LlmError as e:
        raise HTTPException(status_code=e.status, detail={"code": e.code, "message": e.message}) from e
    return AskResponse(category=result.category, answer=result.answer, sources=result.sources, link=result.link)
