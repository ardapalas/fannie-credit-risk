"""POST /loans/explain yanıt şeması (istek gövdesi POST /loans/evaluate ile aynı: KrediGirdisi)."""
from typing import Literal

from pydantic import BaseModel, Field


class NoteFactor(BaseModel):
    ozellik_kodu: str = Field(examples=["guncel_ltv"])
    yon: Literal["artiriyor", "azaltiyor"] = Field(description="Model açısından riski artırıyor / azaltıyor")


class Verification(BaseModel):
    sayilar_gecti: bool = Field(description="Metindeki her sayı verilen sayılardan biriyle eşleşti mi")
    etkenler_gecti: bool = Field(description="Her etken ilk 5 içinde ve yönü SHAP işaretiyle aynı mı")
    kapsama: int = Field(description="İlk 3 etkenden kaçı anıldı (0-3)", examples=[3])
    kiyas_gecti: bool = Field(description="Python'un ürettiği kıyas cümlesi (şoklu senaryo ibaresi dahil) metinde "
                                          "birebir geçiyor mu")
    hatalar: list[str] = Field(description="Doğrulanamayan sayılar, etken hataları ve eksik kıyas cümlesi; "
                                           "boşsa doğrulandı")


class ExplainResponse(BaseModel):
    metin: str = Field(description="LLM'in yazdığı risk notu (doğrulama başarısızsa da döner)")
    etkenler: list[NoteFactor] = Field(description="Notta anılan etkenler (LLM'in yapılandırılmış çıktısı)")
    dogrulama: Verification
