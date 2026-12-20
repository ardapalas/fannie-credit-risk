"""OpenAI (Responses API) istemcisi. Projede OpenAI'ye dokunan TEK dosya: sağlayıcı değişirse
sadece bu dosya değişir. Servis katmanı yalnızca classify / conversation / parse / text / Turn / ToolCall görür.

Kalıp OpenAI dokümanındaki gibi (developers.openai.com, function calling + structured outputs):
- classify: responses.parse(text_format=PydanticModel) -> response.output_parsed
- parse: aynı kalıbın genel hali (risk notu: çağrı başına üretilen enum'lu şema); text: serbest metin
- araç döngüsü: responses.create(tools=...) -> 'function_call' öğeleri -> 'function_call_output' eklenir;
  tüm geçmiş her çağrıda yeniden gönderilir (previous_response_id kullanılmaz, sunucuda durum yok).
  response.output geçmişe olduğu gibi eklenir: reasoning öğeleri de geri gider (doküman şartı).
SDK hataları domain'deki LlmError türlerine çevrilir (rest katmanı onları HTTP koduna çevirir).
"""
import json
import logging
from contextlib import contextmanager
from dataclasses import dataclass, field

import openai
from pydantic import BaseModel, ConfigDict

from api.domain.ask import Category
from api.domain.llm import LlmAuthFailed, LlmError, LlmRateLimited, LlmUnreachable

log = logging.getLogger("uvicorn.error")


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: dict | None          # None: model geçersiz JSON üretti


@dataclass
class Turn:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)


class _Classification(BaseModel):
    """Sınıflandırma çıktısının şeması (strict: ek alan yok, iki alan da zorunlu)."""
    model_config = ConfigDict(extra="forbid")
    category: Category
    reason: str


@contextmanager
def _translate_errors():
    """OpenAI SDK hatalarını domain hatalarına çevirir. Soru metni loglanmaz, sadece hata türü."""
    try:
        yield
    except (openai.AuthenticationError, openai.PermissionDeniedError) as e:
        log.warning("OpenAI kimlik doğrulama hatası: %s", type(e).__name__)
        raise LlmAuthFailed() from e
    except openai.RateLimitError as e:
        log.warning("OpenAI hız sınırı")
        raise LlmRateLimited() from e
    except (openai.APITimeoutError, openai.APIConnectionError) as e:   # Timeout, ConnectionError'ın alt sınıfı
        log.warning("OpenAI'ye ulaşılamadı: %s", type(e).__name__)
        raise LlmUnreachable() from e
    except openai.OpenAIError as e:                                     # 400 (şema/model), 5xx ...
        log.warning("OpenAI hatası: %s", type(e).__name__)
        raise LlmError() from e


def _refused(response) -> bool:
    """Model isteği reddettiyse 'message' öğesinde 'refusal' tipinde içerik parçası olur."""
    return any(getattr(part, "type", None) == "refusal"
               for item in response.output if item.type == "message"
               for part in item.content)


class Conversation:
    """Bir sorunun araç döngüsü. Geçmiş (input öğeleri) bu nesnede tutulur, istek bitince atılır."""

    def __init__(self, client: "OpenAiClient", instructions: str, messages: list[dict]):
        self._client, self._instructions = client, instructions
        self._items: list = list(messages)

    def step(self, tools: list[dict]) -> Turn:
        with _translate_errors():
            response = self._client.sdk.responses.create(model=self._client.model, instructions=self._instructions,
                                                         tools=tools, input=self._items)
        self._items += response.output
        if response.status == "incomplete" or _refused(response):
            return Turn(text="")                # servis bunu no_data'ya çevirir
        calls = []
        for item in response.output:
            if item.type == "function_call":
                try:
                    arguments = json.loads(item.arguments)
                except json.JSONDecodeError:
                    arguments = None
                calls.append(ToolCall(item.call_id, item.name, arguments))
        return Turn(text=response.output_text or "", tool_calls=calls)

    def add_tool_result(self, call_id: str, result: dict) -> None:
        self._items.append({"type": "function_call_output", "call_id": call_id,
                            "output": json.dumps(result, ensure_ascii=False)})


class OpenAiClient:
    def __init__(self, api_key: str, model: str, timeout: float):
        # Kurulum ağa bağlanmaz; ilk istek /ask çağrısında gider. max_retries=1: kullanıcı beklemesin.
        self.sdk = openai.OpenAI(api_key=api_key, timeout=timeout, max_retries=1)
        self.model = model

    def classify(self, instructions: str, messages: list[dict]) -> Category:
        with _translate_errors():
            response = self.sdk.responses.parse(model=self.model, instructions=instructions, input=messages,
                                                text_format=_Classification)
        if _refused(response):
            return Category.off_topic
        if response.status == "incomplete" or response.output_parsed is None:
            return Category.no_data
        return response.output_parsed.category

    def conversation(self, instructions: str, messages: list[dict]) -> Conversation:
        return Conversation(self, instructions, messages)

    def parse(self, instructions: str, messages: list[dict], text_format: type[BaseModel]) -> BaseModel | None:
        """Yapılandırılmış çıktı (strict şema: Pydantic modelinden). Ret veya yarım cevapta None."""
        with _translate_errors():
            response = self.sdk.responses.parse(model=self.model, instructions=instructions, input=messages,
                                                text_format=text_format)
        if _refused(response) or response.status == "incomplete":
            return None
        return response.output_parsed

    def text(self, instructions: str, messages: list[dict]) -> str | None:
        """Serbest metin cevap. Ret, yarım veya boş cevapta None."""
        with _translate_errors():
            response = self.sdk.responses.create(model=self.model, instructions=instructions, input=messages)
        if _refused(response) or response.status == "incomplete":
            return None
        return (response.output_text or "").strip() or None
