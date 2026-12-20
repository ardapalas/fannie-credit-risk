"""Risk notu (POST /loans/explain) iş mantığı: değerlendir -> paket -> LLM -> doğrula.

Değerlendirme mevcut DegerlendirmeServisi üzerinden yapılır (kod kopyalanmaz; evaluate'in davranışı değişmez).
İki mod (değerlendirme betiği ikisini de kullanır; endpoint kısıtlı modu kullanır):
- kisitli (constrained): yapılandırılmış çıktı; etkenler yalnızca verilen ilk 5 koddan oluşan enum.
- kisitsiz (unconstrained): serbest metin; etkenler metinden sezgisel eşleştiriciyle çıkarılır.
Gizlilik: kredi girdisi ve not metni loglanmaz; yalnızca sayımlar ve süre.
"""
import logging
import time
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, create_model

from api.domain import explain as x
from api.domain import kredi as k
from api.domain.llm import LlmNoAnswer, LlmNotConfigured
from api.domain.verification import (DECREASES, INCREASES, FactorClaim, VerificationResult,
                                     factors_from_text, verify)
from api.integration.db.repository import KusakDeposu, VintageDeposu
from api.service.kredi_servisi import DegerlendirmeServisi

log = logging.getLogger("uvicorn.error")


class PortfolioReference:
    """Toplu referans değer (vintage_egri + kusak_ozet). Veri değişmediği için süreç başına bir kez hesaplanır."""
    _cache: x.Reference | None = None

    def __init__(self, vintages: VintageDeposu, cohorts: KusakDeposu):
        self.vintages, self.cohorts = vintages, cohorts

    def get(self) -> x.Reference:
        if PortfolioReference._cache is None:     # hata (ReferenceUnavailable) önbelleğe alınmaz
            PortfolioReference._cache = x.weighted_reference(self.cohorts.hepsi(),
                                                             self.vintages.seriler(None, "batti"))
        return PortfolioReference._cache


def note_schema(codes: list[str]) -> type[BaseModel]:
    """Çağrı başına üretilen strict şema: tüm alanlar zorunlu, ek alan yok, ozellik_kodu = verilen kodlar."""
    strict = ConfigDict(extra="forbid")
    factor = create_model("NoteFactor", __config__=strict,
                          ozellik_kodu=(Literal[tuple(codes)], ...),       # type: ignore[valid-type]
                          yon=(Literal[INCREASES, DECREASES], ...))
    return create_model("RiskNote", __config__=strict, metin=(str, ...), etkenler=(list[factor], ...))


@dataclass(frozen=True)
class ExplainResult:
    text: str
    claims: list[FactorClaim]
    verification: VerificationResult
    package: x.Package


class ExplainService:
    def __init__(self, llm, evaluation: DegerlendirmeServisi, reference: PortfolioReference):
        self.llm, self.evaluation, self.reference = llm, evaluation, reference

    def explain(self, loan: dict, constrained: bool = True) -> ExplainResult:
        if self.llm is None:
            raise LlmNotConfigured()
        started = time.perf_counter()
        evaluation = self.evaluation.degerlendir(loan)       # GecersizGirdi / ModelYuklenmedi yukarı çıkar
        package = x.build_package(evaluation, self.reference.get())
        messages = [{"role": "user", "content": package.text}]
        instructions = x.instructions(constrained, evaluation["aciklama"]["ay"])
        if constrained:
            parsed = self.llm.parse(instructions, messages, note_schema([f.code for f in package.top]))
            if parsed is None:
                raise LlmNoAnswer()
            text = parsed.metin.strip()
            claims = [FactorClaim(e.ozellik_kodu, e.yon) for e in parsed.etkenler]
        else:
            text = self.llm.text(instructions, messages)
            if text is None:
                raise LlmNoAnswer()
            claims = factors_from_text(text, k.OZELLIK_ADI)
        result = verify(text, claims, package.allowed, package.top, x.TOP_K, x.COVERAGE_N,
                        required_phrases=(package.comparison,))
        log.info("explain: mod=%s sayilar=%d/%d etkenler=%d/%d kapsama=%d/%d kiyas=%s sure=%.1fs",
                 "kisitli" if constrained else "kisitsiz", result.numbers.matched, result.numbers.total,
                 result.factors.correct, result.factors.total, result.coverage, result.coverage_of,
                 result.phrases_passed,
                 time.perf_counter() - started)
        return ExplainResult(text, claims, result, package)
