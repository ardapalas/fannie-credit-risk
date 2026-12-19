"""POST /ask iş mantığı: sınıflandır -> (data ise) araç döngüsü -> cevap.

LLM yalnızca data kategorisinde ve araç sonuçlarını gördükten sonra metin yazar. Diğer kategorilerde,
model hiç araç çağırmadan cevap verirse veya NO_DATA yazarsa sabit mesaj döner (deterministik).
"""
import logging
import time
from dataclasses import dataclass, field

from api.domain import ask
from api.domain.ask import Category
from api.service.ask_tools import AskTools

log = logging.getLogger("uvicorn.error")


@dataclass
class AskResult:
    category: Category
    answer: str
    sources: list[dict] = field(default_factory=list)
    link: str | None = None


def _fixed(category: Category) -> AskResult:
    return AskResult(category, ask.MESSAGES[category], link=ask.LOAN_LINK if category == Category.loan else None)


class AskService:
    def __init__(self, llm, tools: AskTools):
        self.llm, self.tools = llm, tools      # llm: OpenAiClient veya testlerde sahte istemci

    def ask(self, question: str, history: list[dict]) -> AskResult:
        if self.llm is None:
            raise ask.LlmNotConfigured()
        started = time.perf_counter()
        messages = history[-ask.MAX_HISTORY_MESSAGES:] + [{"role": "user", "content": question}]
        category = self.llm.classify(ask.CLASSIFY_INSTRUCTIONS, messages)
        result = self._answer(messages) if category == Category.data else _fixed(category)
        # Soru metni loglanmaz (gizlilik): sadece kategori, araçlar ve süre.
        log.info("ask: sınıf=%s sonuç=%s araçlar=%s süre=%.1fs", category.value, result.category.value,
                 [s["tool"] for s in result.sources], time.perf_counter() - started)
        return result

    def _answer(self, messages: list[dict]) -> AskResult:
        conversation = self.llm.conversation(ask.ANSWER_INSTRUCTIONS, messages)
        sources: list[dict] = []
        for _ in range(ask.MAX_TOOL_ROUNDS):
            turn = conversation.step(ask.TOOLS)
            if not turn.tool_calls:
                text = turn.text.strip()
                # Araç çağrılmadan yazılan cevaptaki sayılar veriden gelmez -> kabul edilmez.
                if not text or ask.NO_DATA_TOKEN in text or not sources:
                    return _fixed(Category.no_data)
                return AskResult(Category.data, text, sources)
            for call in turn.tool_calls:
                result = self.tools.run(call.name, call.arguments)
                conversation.add_tool_result(call.call_id, result)
                if "error" not in result:
                    sources.append({"tool": call.name, "args": call.arguments,
                                    "rows": result["rows"][:ask.MAX_SOURCE_ROWS]})
        return _fixed(Category.no_data)        # tur sınırı aşıldı
