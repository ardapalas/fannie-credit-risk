"""POST /ask istek ve yanıt şemaları (Swagger /docs için açıklama ve örneklerle)."""
from typing import Any, Literal

from pydantic import BaseModel, Field

from api.domain.ask import MAX_HISTORY_MESSAGES, MAX_QUESTION_CHARS, Category


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS,
                          examples=["Florida'da 2007'de verilen kredilerin batma oranı ne?"])
    history: list[ChatMessage] = Field(default_factory=list, max_length=MAX_HISTORY_MESSAGES,
                                       description="Önceki mesajlar (en fazla son 6); takip soruları için")


class Source(BaseModel):
    tool: str = Field(description="Çağrılan araç", examples=["state_summary"])
    args: dict[str, Any] = Field(examples=[{"state": "FL", "year": 2007}])
    rows: list[dict[str, Any]] = Field(description="Aracın döndürdüğü toplulaştırılmış satırlar (en fazla 50)")


class AskResponse(BaseModel):
    category: Category = Field(description="data / loan / off_topic / no_data")
    answer: str = Field(examples=["2007'de Florida'da verilen kredilerin %31,2'si batmış (6.410 kredi)."])
    sources: list[Source] = Field(default_factory=list, description="Cevabın dayandığı veri (sadece data)")
    link: str | None = Field(default=None, description="loan kategorisinde Kredi Değerlendirme sayfası",
                             examples=["/kredi"])
