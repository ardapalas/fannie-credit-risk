"""POST /loans/evaluate ve GET /loans/options semalari."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from api.domain.kredi import EYALETLER

Eyalet = Literal[tuple(EYALETLER)]  # type: ignore[valid-type]


class KrediGirdisi(BaseModel):
    """Kredinin baslangic bilgileri ve varsayimlar. Kategorik alanlar sadece egitimde gorulen kodlari kabul eder."""
    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "kredi_skoru": 720, "ortak_borclu_skoru": 735, "borclu_sayisi": 2, "ltv": 80, "cltv": 80,
        "borc_gelir": 36, "faiz": 6.25, "tutar": 200000, "vade": 360, "eyalet": "CA", "kredi_amaci": "P",
        "oturma_durumu": "P", "konut_tipi": "SF", "kanal": "R", "ilk_ev": "N", "mi_yuzdesi": 0, "mi_tipi": "yok",
        "degerlendirme_ay": "2007-01", "issizlik_artis": 0, "ev_fiyati_degisim": 0, "faiz_degisim": 0}]})

    # Borclu
    kredi_skoru: int = Field(ge=300, le=850, description="Borçlunun başlangıçtaki kredi skoru (FICO)")
    ortak_borclu_skoru: int | None = Field(None, ge=300, le=850,
                                           description="Ortak borçlunun skoru (yalnız borçlu sayısı ≥ 2 ise)")
    borclu_sayisi: int = Field(ge=1, le=10, description="Borçlu sayısı")
    borc_gelir: float | None = Field(None, ge=0, le=65, description="Borç / gelir oranı (%); boş bırakılabilir")
    ilk_ev: Literal["Y", "N", "U"] = Field("U", description="İlk ev alıcısı: Y evet, N hayır, U bilinmiyor")
    # Kredi
    faiz: float = Field(ge=1, le=15, description="Kredi faizi (%)")
    tutar: float = Field(ge=10_000, le=2_000_000, description="Kredi tutarı (USD)")
    vade: int = Field(ge=60, le=480, description="Vade (ay)")
    ltv: float = Field(ge=1, le=200, description="Kredi / değer oranı (%)")
    cltv: float | None = Field(None, ge=1, le=200, description="Birleşik LTV (%); boşsa LTV kullanılır")
    kredi_amaci: Literal["P", "C", "R", "U"] = Field(description="P satın alma, C nakitli refinansman, R refinansman, U belirtilmemiş")
    kanal: Literal["R", "C", "B"] = Field(description="R perakende, C muhabir, B aracı")
    mi_yuzdesi: float | None = Field(None, ge=0, le=50, description="Mortgage sigortası kapsama yüzdesi; LTV ≤ 80 ise 0 sayılır")
    mi_tipi: Literal["1", "2", "yok"] = Field("yok", description="1 borçlu öder, 2 kredi veren öder, yok")
    # Konut
    eyalet: Eyalet = Field(description="Konutun eyaleti (posta kodu)")
    konut_tipi: Literal["SF", "PU", "CO", "MH", "CP"] = Field(description="SF müstakil, PU site, CO condo, MH prefabrik, CP kooperatif")
    oturma_durumu: Literal["P", "S", "I"] = Field(description="P ana konut, S ikinci konut, I yatırım")
    # Varsayimlar
    degerlendirme_ay: str = Field("2020-02", pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
                                  description="Kredinin verildiği / değerlendirildiği ay (YYYY-AA); makro koşullar bu ayda sabit")
    issizlik_artis: float = Field(0, ge=0, le=6, description="Eyalet işsizliğine şok (puan), 12 ayda doğrusal")
    ev_fiyati_degisim: float = Field(0, ge=-30, le=0, description="Ev fiyatı şoku (%; -10 = %10 düşüş), 12 ayda doğrusal")
    faiz_degisim: float = Field(0, ge=-1, le=1, description="Piyasa faizine şok (puan), 12 ayda doğrusal")

    @model_validator(mode="after")
    def tutarlilik(self):
        if self.cltv is not None and self.cltv < self.ltv:
            raise ValueError("cltv, ltv'den küçük olamaz")
        if self.ortak_borclu_skoru is not None and self.borclu_sayisi < 2:
            raise ValueError("ortak_borclu_skoru yalnız borclu_sayisi ≥ 2 ise verilebilir")
        return self


class OzetNokta(BaseModel):
    ay: int = Field(examples=[36])
    batma: float = Field(description="Birikimli batma olasılığı (0-1)", examples=[0.031])
    erken: float = Field(description="Birikimli erken kapanış olasılığı (0-1)", examples=[0.42])


class EgriNoktasi(OzetNokta):
    acik: float = Field(description="Hâlâ açık olma olasılığı")
    aylik_batma: float = Field(description="O ayki (koşullu) batma olasılığı")
    aylik_erken: float = Field(description="O ayki (koşullu) erken kapanış olasılığı")


class Etken(BaseModel):
    ozellik: str = Field(examples=["guncel_ltv"])
    ad: str = Field(examples=["Güncel LTV"])
    deger: str = Field(description="Açıklama ayındaki özellik değeri", examples=["80"])
    katki: float = Field(description="Batma ham skoruna katkı (pozitif: riski artırır)", examples=[0.21])


class Aciklama(BaseModel):
    ay: int = Field(description="Katkıların hesaplandığı ay", examples=[24])
    birim: str
    taban: float = Field(description="Katkıların başladığı beklenen ham skor")
    etkenler: list[Etken] = Field(description="Mutlak katkıya göre en etkili 8 özellik")


class DegerlendirmeSonucu(BaseModel):
    ozet: list[OzetNokta] = Field(description="12, 36 ve 60. ay")
    egri: list[EgriNoktasi] = Field(description="60 aylık eğri")
    aciklama: Aciklama
    uyarilar: list[str]
    varsayimlar: dict = Field(description="Değerlendirme ayı, şoklar, geçiş ve ufuk")
    not_: str = Field(alias="not", description="Prototip notu")

    model_config = ConfigDict(populate_by_name=True)


class Secenek(BaseModel):
    kod: str
    ad: str


class Kombinasyon(BaseModel):
    konut_tipi: str
    oturma_durumu: str
    kredi_amaci: str


class SecenekYaniti(BaseModel):
    kodlar: dict[str, list[Secenek]] = Field(description="Kategorik alanlar için geçerli kodlar (eğitimde görülen)")
    eyaletler: list[str]
    araliklar: dict[str, dict[str, float]] = Field(description="Sayısal alanların kabul edilen aralığı")
    egitim_araliklari: dict[str, dict[str, float]] = Field(description="Eğitimdeki %1 – %99 aralığı (uyarı eşiği)")
    kombinasyonlar: list[Kombinasyon] = Field(description="Eğitimde en az 30 kredide görülen konut tipi × oturma × "
                                                          "amaç kodları (diğerleri uyarı üretir)")
    makro_aylar: dict[str, str] = Field(description="Değerlendirme ayı için ilk / son / varsayılan")
    ornek_kredi: dict = Field(description="Tipik değerler (gerçek bir kredi değil)")
    not_: str = Field(alias="not")

    model_config = ConfigDict(populate_by_name=True)
