"""POST /loans/explain, referans hesabı, paket ve OpenAI istemcisinin parse/text metotları.
Gerçek OpenAI ÇAĞRILMAZ (sahte LLM); model SAHTE (conftest.SahteModel), veri sentetik.

Sahte model: her ay q = (0,990; 0,004; 0,006) -> 36 ay birikimli batma %12,14, erken %18,2.
İlk 5 etken (mutlak katkı): kredi skoru (−), en düşük borçlu skoru (−), güncel LTV (+), kredi yaşı (+),
borç/gelir eksik (+). Referans testlerde sabit %5,00 -> kat oranı 2,4."""
from types import SimpleNamespace

import httpx2
import openai
import pytest

from api.domain import explain as x
from api.domain.llm import LlmAuthFailed, LlmRateLimited
from api.domain.nesneler import EgriNoktasi, KusakOzeti, VintageSerisi
from api.domain.verification import DECREASES, INCREASES, FactorClaim
from api.integration.llm.client import OpenAiClient
from api.main import app
from api.service.bagimliliklar import kredi_modeli, llm_client, portfolio_reference
from api.service.explain_service import ExplainService, PortfolioReference, note_schema
from api.tests.conftest import TIPIK_KREDI

REFERENCE = x.Reference(value=0.05, cohorts=32, loans=688_611)
TOP5 = ["borrower_credit_score_at_origination", "skor_min", "guncel_ltv", "yas", "dti_eksik"]
COMPARISON = "Bu oran, 2005–2012 kuşaklarının ilk 36 aydaki ortalamasının (%5,00) 2,4 katıdır."
GOOD_TEXT = ("Bu kredinin 36 ay içinde batma olasılığı %12,14. " + COMPARISON + " Model açısından, 24. aydaki katkılara göre riski en çok "
             "azaltan etkenler kredi skoru ve en düşük borçlu skoru; en çok artıran etken güncel LTV (80).")
GOOD_FACTORS = [{"ozellik_kodu": "borrower_credit_score_at_origination", "yon": DECREASES},
                {"ozellik_kodu": "skor_min", "yon": DECREASES},
                {"ozellik_kodu": "guncel_ltv", "yon": INCREASES}]


class FakeNoteLlm:
    """OpenAiClient.parse / text ile aynı arayüz. note: dict ise şemayla DOĞRULANIR (gerçek strict çıktı gibi);
    başka bir nesne ise olduğu gibi döner (şemayı çiğneyen bir model taklidi)."""

    def __init__(self, note=None, text=None, error=None):
        self.note, self.text_answer, self.error = note, text, error
        self.calls = []

    def parse(self, instructions, messages, text_format):
        self.calls.append(("parse", instructions, messages, text_format))
        if self.error:
            raise self.error
        return text_format.model_validate(self.note) if isinstance(self.note, dict) else self.note

    def text(self, instructions, messages):
        self.calls.append(("text", instructions, messages, None))
        if self.error:
            raise self.error
        return self.text_answer


def note(text=GOOD_TEXT, factors=GOOD_FACTORS):
    return {"metin": text, "etkenler": factors}


@pytest.fixture
def llm(istemci):
    """llm(FakeNoteLlm(...)) -> istemci; referans sabit (sentetik veritabanında yaş 35 noktası yok)."""
    def kur(sahte):
        app.dependency_overrides[llm_client] = lambda: sahte
        app.dependency_overrides[portfolio_reference] = lambda: SimpleNamespace(get=lambda: REFERENCE)
        return istemci
    yield kur
    app.dependency_overrides.pop(llm_client, None)
    app.dependency_overrides.pop(portfolio_reference, None)


def explain(c, **change):
    return c.post("/loans/explain", json={**TIPIK_KREDI, **change})


# --- endpoint: doğrulama ---------------------------------------------------------------------------

def test_dogru_not_gecer(llm):
    r = explain(llm(FakeNoteLlm(note())))
    assert r.status_code == 200
    j = r.json()
    assert j["metin"] == GOOD_TEXT
    assert j["etkenler"] == GOOD_FACTORS
    assert j["dogrulama"] == {"sayilar_gecti": True, "etkenler_gecti": True, "kapsama": 3, "kiyas_gecti": True,
                              "hatalar": []}


def test_uydurma_sayi_yakalanir_metin_yine_doner(llm):
    text = GOOD_TEXT.replace(" Model açısından", " 12 ay içinde ise %3,7. Model açısından")
    j = explain(llm(FakeNoteLlm(note(text)))).json()
    assert j["metin"] == text
    assert j["dogrulama"]["sayilar_gecti"] is False and j["dogrulama"]["etkenler_gecti"] is True
    assert j["dogrulama"]["hatalar"] == ["Doğrulanamayan sayı: %3,7"]     # 12 geçiş ayı olarak pakette var


def test_ilk_k_disi_etken_yakalanir(llm):
    # strict şema bunu engeller; şemayı çiğneyen model taklidi (doğrulayıcı yine de yakalamalı)
    raw = SimpleNamespace(metin=GOOD_TEXT, etkenler=[SimpleNamespace(ozellik_kodu=c["ozellik_kodu"], yon=c["yon"])
                                                     for c in GOOD_FACTORS]
                          + [SimpleNamespace(ozellik_kodu="issizlik_eyalet", yon=INCREASES)])
    d = explain(llm(FakeNoteLlm(raw))).json()["dogrulama"]
    assert d["etkenler_gecti"] is False and d["hatalar"] == ["İlk 5 etken dışında: issizlik_eyalet"]


def test_ters_yon_yakalanir(llm):
    factors = [*GOOD_FACTORS[:2], {"ozellik_kodu": "guncel_ltv", "yon": DECREASES}]
    d = explain(llm(FakeNoteLlm(note(factors=factors)))).json()["dogrulama"]
    assert d["etkenler_gecti"] is False
    assert d["hatalar"] == ["Yön hatası: Güncel LTV (model: artırıyor, metin: azaltıyor)"]


def test_eksik_kapsama(llm):
    factors = [GOOD_FACTORS[0], {"ozellik_kodu": "yas", "yon": INCREASES}]     # yas 4. sırada
    d = explain(llm(FakeNoteLlm(note(factors=factors)))).json()["dogrulama"]
    assert d["kapsama"] == 1
    assert d["etkenler_gecti"] is True and d["hatalar"] == []            # kapsama hata değil, ayrı ölçü


# --- endpoint: LLM'e giden paket ve şema -----------------------------------------------------------

def test_paket_hazir_sayilar_ve_katki_sayisi_yok(llm):
    sahte = FakeNoteLlm(note())
    explain(llm(sahte))
    _, instructions, messages, _ = sahte.calls[0]
    text = messages[0]["content"]
    assert len(messages) == 1 and messages[0]["role"] == "user"
    for s in ("36 ay içinde batma olasılığı: %12,14", "erken kapanış olasılığı: %18,2", "%5,00", x.REFERENCE_DEFINITION,
              "KIYAS CÜMLESİ (", ": " + COMPARISON, "24. aydaki SHAP",
              "Değerlendirme ayı: 2007-01"):
        assert s in text, s
    assert "şoklu" not in text                                              # TIPIK_KREDI şoksuz
    assert [line.split("|")[0].removeprefix("- kod=").strip() for line in text.splitlines()
            if line.startswith("- kod=")] == TOP5                          # SHAP sırasıyla, numarasız
    assert "0,5" not in text and "0.5" not in text and "0,3" not in text   # katkı sayıları gitmez
    assert "neden" in instructions and "24. aydaki" in instructions and "36 ay birikimli" in instructions
    assert "KIYAS CÜMLESİ" in instructions and "AYNEN" in instructions       # kıyas cümlesi Python'dan
    assert "değeriyle birlikte" in instructions and "Güncel LTV (105,56)" in instructions
    assert "Kredi amacı (Satın alma)" in instructions and "referansın üzerinde" not in text
    assert "erken kapanış olasılığını" in instructions                     # erken kapanış bir cümleyle
    assert "uyarı" not in instructions.lower() and "UYARILAR" not in text   # uyarılar risk notuna girmez


def test_sema_strict_ve_enum_ilk_5(llm):
    sahte = FakeNoteLlm(note())
    explain(llm(sahte))
    schema = sahte.calls[0][3].model_json_schema()
    factor = schema["$defs"]["NoteFactor"]
    assert schema["additionalProperties"] is False and factor["additionalProperties"] is False
    assert set(schema["required"]) == {"metin", "etkenler"} and set(factor["required"]) == {"ozellik_kodu", "yon"}
    assert factor["properties"]["ozellik_kodu"]["enum"] == TOP5
    assert factor["properties"]["yon"]["enum"] == [INCREASES, DECREASES]


def test_sema_disi_kod_reddedilir():
    with pytest.raises(ValueError):
        note_schema(TOP5).model_validate(note(factors=[{"ozellik_kodu": "issizlik_eyalet", "yon": INCREASES}]))


def test_evaluate_yaniti_degismez(llm):
    c = llm(FakeNoteLlm(note()))
    once = c.post("/loans/evaluate", json=TIPIK_KREDI).json()
    assert explain(c).status_code == 200
    assert c.post("/loans/evaluate", json=TIPIK_KREDI).json() == once


# --- endpoint: hatalar -----------------------------------------------------------------------------

def test_anahtar_yoksa_503(istemci):
    r = explain(istemci)                       # conftest: OPENAI_API_KEY boş -> llm_client None
    assert r.status_code == 503 and r.json()["detail"]["code"] == "llm_not_configured"


def test_gecersiz_girdi_422_llm_cagrilmaz(llm):
    sahte = FakeNoteLlm(note())
    assert explain(llm(sahte), kredi_skoru=900).status_code == 422
    assert explain(llm(sahte), degerlendirme_ay="1990-01").status_code == 422     # makro verisi yok
    assert sahte.calls == []


def test_model_yoksa_503(llm, sahte_model):
    sahte = FakeNoteLlm(note())
    c = llm(sahte)
    app.dependency_overrides[kredi_modeli] = lambda: None
    try:
        assert explain(c).status_code == 503
    finally:
        app.dependency_overrides[kredi_modeli] = lambda: sahte_model      # conftest'teki gibi geri yükle
    assert sahte.calls == []


def test_referans_yoksa_503(istemci):
    # gerçek referans yolu: sentetik veritabanında yaş 35 vintage noktası yok
    app.dependency_overrides[llm_client] = lambda: FakeNoteLlm(note())
    try:
        r = explain(istemci)
    finally:
        app.dependency_overrides.pop(llm_client, None)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "reference_unavailable"
    assert PortfolioReference._cache is None


@pytest.mark.parametrize("error, status, code", [(LlmRateLimited(), 429, "llm_rate_limited"),
                                                 (LlmAuthFailed(), 503, "llm_auth_failed")])
def test_llm_hatalari(llm, error, status, code):
    r = explain(llm(FakeNoteLlm(error=error)))
    assert r.status_code == status and r.json()["detail"]["code"] == code


def test_llm_cevap_vermezse_502(llm):
    r = explain(llm(FakeNoteLlm(note=None)))
    assert r.status_code == 502 and r.json()["detail"]["code"] == "llm_no_answer"


# --- /health ---------------------------------------------------------------------------------------

def test_health_llm_hazir(istemci):
    assert istemci.get("/health").json()["llm_hazir"] is False
    app.dependency_overrides[llm_client] = lambda: FakeNoteLlm()
    try:
        assert istemci.get("/health").json()["llm_hazir"] is True
    finally:
        app.dependency_overrides.pop(llm_client, None)


# --- servis: kısıtsız mod (değerlendirme betiği kullanır) ------------------------------------------

def evaluation(shocks=(0, 0, 0), warnings=()):
    """DegerlendirmeServisi.degerlendir() çıktısının paket için gereken kısmı."""
    factors = [("borrower_credit_score_at_origination", "Kredi skoru", "740", -0.5),
               ("guncel_ltv", "Güncel LTV", "95", 0.3), ("faiz_farki", "Faiz farkı (kredi − piyasa)", "0.5", 0.2),
               ("yas", "Kredi yaşı (ay)", "23", 0.1), ("skor_min", "En düşük borçlu skoru", "740", -0.05),
               ("issizlik_eyalet", "Eyalet işsizliği", "4", 0.01)]
    return {"egri": [{"ay": t, "batma": 0.068 * t / 36, "erken": 0.3 * t / 36} for t in range(1, 61)],
            "aciklama": {"ay": 24, "etkenler": [{"ozellik": o, "ad": a, "deger": d, "katki": v}
                                                for o, a, d, v in factors]},
            "varsayimlar": {"degerlendirme_ay": "2020-02", "issizlik_artis": shocks[0], "ev_fiyati_degisim": shocks[1],
                            "faiz_degisim": shocks[2], "gecis_ay": 12},
            "uyarilar": list(warnings)}


def service(llm, ev=None):
    return ExplainService(llm, SimpleNamespace(degerlendir=lambda loan: ev or evaluation()),
                          SimpleNamespace(get=lambda: x.Reference(0.029, 32, 1000)))


def test_kisitsiz_mod_etkenleri_metinden_cikarir():
    text = ("36 ay içinde batma olasılığı %6,80. Bu oran, 2005–2012 kuşaklarının ilk 36 aydaki ortalamasının "
            "(%2,90) 2,3 katıdır. Model açısından güncel LTV ve faiz farkı "
            "riski artırıyor; kredi skoru ise riski azaltıyor.")
    sahte = FakeNoteLlm(text=text)
    r = service(sahte).explain({}, constrained=False)
    assert sahte.calls[0][0] == "text" and "yalnızca notun metni" in sahte.calls[0][1]
    assert {(c.code, c.direction) for c in r.claims} == {("guncel_ltv", INCREASES), ("faiz_farki", INCREASES),
                                                         ("borrower_credit_score_at_origination", DECREASES)}
    assert r.verification.passed and r.verification.coverage == 3


def test_kisitsiz_modda_ilk_k_disi_etken_yakalanir():
    text = "Batma olasılığı %6,8. Eyalet işsizliği riski artırıyor."        # 6. sırada: ilk 5 dışında
    r = service(FakeNoteLlm(text=text)).explain({}, constrained=False)
    assert r.verification.factors.errors == ("İlk 5 etken dışında: issizlik_eyalet",)


def test_kisitsiz_mod_bos_cevap_hata():
    from api.domain.llm import LlmNoAnswer
    with pytest.raises(LlmNoAnswer):
        service(FakeNoteLlm(text=None)).explain({}, constrained=False)


# --- domain: paket, biçimlendirme, referans --------------------------------------------------------

SHOCK_WARNING = ("Şok uygulandı (işsizlik +2 puan, ev fiyatı -10%, faiz +0.5 puan): ilk 12 ayda doğrusal, "
                 "sonra sabit. Bu bir 'ya olursa' varsayımıdır, tahmin değildir.")
RANGE_WARNING = ("Faiz (9.5) eğitimdeki kredilerin %98'inin bulunduğu aralığın dışında (4.25 – 8.125); "
                 "model bu bölgede az veri gördü.")


def test_paket_sok_satiri_uyarilar_girmez():
    p = x.build_package(evaluation(shocks=(2, -10, 0.5), warnings=[RANGE_WARNING, SHOCK_WARNING]),
                        x.Reference(0.029, 32, 1000))
    assert "eyalet işsizliği +2 puan, ev fiyatı %10 düşüş, piyasa faizi +0,5 puan" in p.text
    assert "değer=0,5 |" in p.text                                       # evaluate "0.5" verir
    # uyarılar risk notu paketine girmez (sayfada değerlendirme sonucunda gösteriliyor)
    assert "UYARI" not in p.text and "Şok uygulandı" not in p.text and "9.5" not in p.text and "8,125" not in p.text
    assert "şoklu senaryoda" in p.comparison                             # şok bilgisi kıyas cümlesinde kalır
    assert p.probability == pytest.approx(0.068) and p.ratio == pytest.approx(0.068 / 0.029)
    from api.domain.verification import check_numbers
    assert check_numbers("Ev fiyatlarında %10 düşüş ve işsizlikte 2 puan artış varsayımıyla %6,80.", p.allowed).passed
    assert not check_numbers("Faiz (9,5) eğitim aralığının dışında.", p.allowed).passed   # uyarı sayısı izinli değil
    assert not check_numbers("İlk 3 etken", p.allowed).passed           # sıra numarası pakette yok


def test_paket_sokta_kiyas_cumlesi_sok_ibaresi_tasir():
    p = x.build_package(evaluation(shocks=(0, -10, 0)), x.Reference(0.029, 32, 1000))
    assert p.comparison == ("Bu oran, şoklu senaryoda, 2005–2012 kuşaklarının ilk 36 aydaki ortalamasının (%2,90) "
                            "2,3 katıdır.")
    assert p.comparison in p.text
    plain = x.build_package(evaluation(), x.Reference(0.029, 32, 1000))
    assert plain.comparison == "Bu oran, 2005–2012 kuşaklarının ilk 36 aydaki ortalamasının (%2,90) 2,3 katıdır."
    assert "şoklu" not in plain.text and "ŞOK NOTU" not in plain.text and "UYARILAR" not in plain.text
    for t in (p.text, plain.text):                                       # ayrı üstünde/altında etiketi yok
        assert "referansın üzerinde" not in t and "referansa yakın" not in t


def test_kiyas_cumlesi_ve_sok_tespiti():
    assert x.comparison_sentence(20.66, 0.0254, True) == \
        "Bu oran, şoklu senaryoda, 2005–2012 kuşaklarının ilk 36 aydaki ortalamasının (%2,54) 20,7 katıdır."
    assert x.comparison_sentence(0.2, 0.0254, False) == \
        "Bu oran, 2005–2012 kuşaklarının ilk 36 aydaki ortalamasının (%2,54) 0,2 katıdır."
    assert x.comparison_sentence(0.05, 0.0254, False).endswith("(%2,54) 0,05 katıdır.")
    assert x.REFERENCE_DECIMALS == 2
    assert not hasattr(x, "REFERENCE_NEAR_BAND") and not hasattr(x, "comparison")
    base = {"issizlik_artis": 0, "ev_fiyati_degisim": 0, "faiz_degisim": 0}
    assert not x.is_shocked(base)
    assert all(x.is_shocked({**base, key: v}) for key, v in
               [("issizlik_artis", 2), ("ev_fiyati_degisim", -10), ("faiz_degisim", -0.5)])


@pytest.mark.parametrize("value, decimals, expected", [(0.068, 2, "%6,80"), (0.12144, 2, "%12,14"),
                                                       (0.0042, 2, "%0,42"), (0.0, 2, "%0,00"),
                                                       (0.05, 1, "%5,0"), (0.18213, 1, "%18,2"), (0.0042, 1, "%0,4")])
def test_format_percent(value, decimals, expected):
    # ekrandaki gibi sabit ondalık (bicim.ts yuzde: batma 2, erken 1)
    assert x.format_percent(value, decimals) == expected


@pytest.mark.parametrize("value, expected", [("0.5", "0,5"), ("6.25", "6,25"), ("105.56", "105,56"),
                                             ("6.75", "6,75"), ("250 000", "250 000"),
                                             ("80", "80"), ("CA (California)", "CA (California)"), ("evet", "evet")])
def test_turkish_value(value, expected):
    assert x.turkish_value(value) == expected


def test_format_ratio_ve_karsilastirma():
    assert x.format_ratio(2.36) == "2,4" and x.format_ratio(0.05) == "0,05"


# --- kıyas cümlesi doğrulaması (kiyas_gecti) -------------------------------------------------------

def test_kiyas_cumlesi_eksikse_yakalanir(llm):
    text = GOOD_TEXT.replace(COMPARISON, "Bu, tarihsel ortalamanın 2,4 katıdır.")
    j = explain(llm(FakeNoteLlm(note(text)))).json()["dogrulama"]
    assert j["kiyas_gecti"] is False and j["sayilar_gecti"] is True
    assert j["hatalar"] == ["Cümle metinde birebir yok: " + COMPARISON]


def test_sok_ibaresi_atlanirsa_kiyas_gecmez():
    shocked = evaluation(shocks=(2, 0, 0))
    sentence = x.build_package(shocked, x.Reference(0.029, 32, 1000)).comparison
    without = sentence.replace("şoklu senaryoda, ", "")
    good = service(FakeNoteLlm(text="Olasılık %6,80. " + sentence + " Kredi skoru (740) riski azaltıyor."), shocked)
    bad = service(FakeNoteLlm(text="Olasılık %6,80. " + without + " Kredi skoru (740) riski azaltıyor."), shocked)
    assert good.explain({}, constrained=False).verification.phrases_passed
    r = bad.explain({}, constrained=False).verification
    assert not r.phrases_passed and not r.passed


@pytest.mark.parametrize("text, ok", [
    ("Olasılık %6,8. Bu oran, X (%2,5) 0,2 katıdır. Devam.", True),
    ("Olasılık %6,8. Bu oran,\nX (%2,5)  0,2 katıdır", True),               # boşluk / satır sonu / son nokta
    ("Bu oran, X (%2,5) 0,2 katı.", False),                                   # ek değişmiş
    ("Bu oran, X (%2,50) 0,2 katıdır.", False),                               # sayı biçimi değişmiş
    ("bu oran, X (%2,5) 0,2 katıdır.", False),                                # harf değişmiş
])
def test_contains_phrase_birebir(text, ok):
    from api.domain.verification import contains_phrase
    assert contains_phrase(text, "Bu oran, X (%2,5) 0,2 katıdır.") is ok


# --- etken adı / değeri (çift parantez yok) ---------------------------------------------------------

@pytest.mark.parametrize("code, name, value, expected", [
    ("loan_purpose", "Kredi amacı", "P (Satın alma)", ("Kredi amacı", "Satın alma")),
    ("channel", "Kanal", "R (Perakende (banka))", ("Kanal", "Perakende, banka")),
    ("property_state", "Eyalet", "FL", ("Eyalet", "FL")),                    # etiketsiz kod aynen
    ("issizlik_degisim", "İşsizlik değişimi (başlangıçtan beri)", "0",
     ("İşsizlik değişimi, başlangıçtan beri", "0")),
    ("faiz_farki", "Faiz farkı (kredi − piyasa)", "0.62", ("Faiz farkı, kredi − piyasa", "0,62")),
    ("guncel_ltv", "Güncel LTV", "105.56", ("Güncel LTV", "105,56")),          # yuvarlama yok
    ("dti_eksik", "Borç/gelir eksik", "evet", ("Borç/gelir eksik", "evet")),
])
def test_note_factor(code, name, value, expected):
    assert x.note_factor(code, name, value) == expected


def test_kategorik_kodlar_note_factor_ile_uyumlu():
    """Evaluate'in kategorik değer biçimi ('kod (etiket)') değişirse bu test uyarır."""
    from api.domain import kredi as k
    from api.service.kredi_servisi import _deger_metni
    for field, column in k.KATEGORI_SUTUNU.items():
        for code, label in k.KODLAR.get(field, {}).items():
            name, shown = x.note_factor(column, "Ad", _deger_metni(column, code))
            assert "(" not in shown and ")" not in shown and shown, (field, code)


def test_pakette_cift_parantez_yok():
    ev = evaluation()
    ev["aciklama"]["etkenler"][0] = {"ozellik": "loan_purpose", "ad": "Kredi amacı", "deger": "P (Satın alma)",
                                     "katki": -0.5}
    ev["aciklama"]["etkenler"][1] = {"ozellik": "issizlik_degisim", "ad": "İşsizlik değişimi (başlangıçtan beri)",
                                     "deger": "0", "katki": 0.3}
    text = x.build_package(ev, x.Reference(0.029, 32, 1000)).text
    assert "ad=Kredi amacı | değer=Satın alma |" in text
    assert "ad=İşsizlik değişimi, başlangıçtan beri | değer=0 |" in text


def _series(quarter, points, event="batti", kind="gercek"):
    return VintageSerisi(quarter, "egitim", event, kind, [EgriNoktasi(a, v) for a, v in points])


def test_agirlikli_referans():
    cohorts = [KusakOzeti("2005Q1", "egitim", 100, 0, 0, 0), KusakOzeti("2006Q1", "egitim", 300, 0, 0, 0),
               KusakOzeti("2012Q4", "test", 50, 0, 0, 0)]
    series = [_series("2005Q1", [(34, 0.01), (35, 0.02)]), _series("2006Q1", [(35, 0.06)]),
              _series("2012Q4", [(34, 0.5)]),                              # yaş 35 noktası yok (küçük hücre)
              _series("2005Q1", [(35, 0.9)], event="erken_kapatti"), _series("2005Q1", [(35, 0.9)], kind="lgbm")]
    r = x.weighted_reference(cohorts, series)
    assert r.value == pytest.approx((0.02 * 100 + 0.06 * 300) / 400)
    assert (r.cohorts, r.loans) == (2, 400)
    with pytest.raises(x.ReferenceUnavailable):
        x.weighted_reference(cohorts, [_series("2005Q1", [(34, 0.01)])])
    assert x.REFERENCE_AGE == 35


def test_referans_yasi_35():
    """Varsayılan yaş 35: yaş 34/35/36 noktaları farklıyken yalnız yaş 35 değeri seçilir."""
    cohorts = [KusakOzeti("2005Q1", "egitim", 100, 0, 0, 0)]
    series = [_series("2005Q1", [(34, 0.034), (35, 0.035), (36, 0.036)])]
    assert x.weighted_reference(cohorts, series).value == pytest.approx(0.035)
    assert x.REFERENCE_AGE == x.HORIZON - 1


def test_egri_36_ay_yas_0_35(istemci):
    """Evaluate'in 36. ay birikimli değeri tam 36 aylık adımdır (yaş 0..35): vintage'ın yaş 35 noktasıyla aynı
    kapsam. Sahte modelde aylık q sabit olduğundan zincir kapalı biçimde hesaplanır."""
    egri = istemci.post("/loans/evaluate", json=TIPIK_KREDI).json()["egri"]
    point = next(e for e in egri if e["ay"] == x.HORIZON)
    q_open, q_default = 0.990, 0.004
    expected = sum(q_open ** t * q_default for t in range(x.HORIZON))     # t = yaş 0..35
    assert point["batma"] == pytest.approx(expected)
    assert point["batma"] != pytest.approx(expected + q_open ** x.HORIZON * q_default)   # 37 adım değil


# --- OpenAI istemcisi: parse / text (sahte SDK; ağ yok) --------------------------------------------

def _client(create=None, parse=None):
    c = OpenAiClient(api_key="test", model="gpt-6.1-terra", timeout=1)
    c.sdk = SimpleNamespace(responses=SimpleNamespace(create=create, parse=parse))
    return c


def _response(status="completed", refusal=False, parsed=None, text=""):
    content = [SimpleNamespace(type="refusal" if refusal else "output_text")]
    return SimpleNamespace(status=status, output=[SimpleNamespace(type="message", content=content)],
                           output_parsed=parsed, output_text=text)


def test_istemci_parse():
    sent = {}

    def parse(**kw):
        sent.update(kw)
        return _response(parsed="P")
    assert _client(parse=parse).parse("i", [{"role": "user", "content": "m"}], dict) == "P"
    assert sent["text_format"] is dict and sent["instructions"] == "i" and sent["model"] == "gpt-6.1-terra"
    assert _client(parse=lambda **_: _response(refusal=True, parsed="P")).parse("i", [], dict) is None
    assert _client(parse=lambda **_: _response(status="incomplete", parsed="P")).parse("i", [], dict) is None


def test_istemci_text():
    assert _client(create=lambda **kw: _response(text="  not  ")).text("i", []) == "not"
    assert _client(create=lambda **kw: _response(text="   ")).text("i", []) is None
    assert _client(create=lambda **kw: _response(refusal=True, text="x")).text("i", []) is None
    assert _client(create=lambda **kw: _response(status="incomplete", text="x")).text("i", []) is None


def test_istemci_parse_text_hata_cevirir():
    req = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    err = openai.AuthenticationError("x", response=httpx2.Response(401, request=req), body=None)

    def boom(**_):
        raise err
    with pytest.raises(LlmAuthFailed):
        _client(parse=boom).parse("i", [], dict)
    with pytest.raises(LlmAuthFailed):
        _client(create=boom).text("i", [])


# --- değerlendirme metrikleri (rozeti etkilemez; 5. adımdaki betik kullanır) -------------------------

@pytest.mark.parametrize("text, found", [
    ("Model açısından güncel LTV riski en çok artıran etken.", ()),
    ("Yüksek LTV yüzünden risk artıyor.", ("yüzünden",)),
    ("Kredi skoru nedeniyle risk düşük.", ("nedeniyle", "nedeni")),   # "nedeni" kökü de eşleşir
    ("Riskin nedeni güncel LTV.", ("nedeni",)),
    ("Bu durum batmaya neden oluyor.", ("neden ol",)),
    ("Sebebi faiz farkı; skor sebebiyle düşük.", ("sebeb",)),
    ("Ev fiyatı düşüşünden dolayı risk yüksek.", ("dolayı",)),
    ("LTV riskin artmasına YOL AÇIYOR.", ("yol aç",)),
    ("Şok sonucunda risk arttı; risk LTV'den kaynaklanıyor.", ("sonucunda", "kaynaklan")),
    ("Faiz şoku temerrüdü tetikliyor.", ("tetikl",)),
])
def test_causal_language(text, found):
    assert x.causal_language(text) == found


def test_causal_language_kelime_basinda_arar():
    assert x.causal_language("Hükümetin sebepsiz kararı") == ("sebep",)       # kök kelime başında: yakalanır
    assert x.causal_language("Belirsizlik yüksek; risk artıyor.") == ()      # 'yarattığı' vb. yok
    assert x.causal_language("İçinde 'neden' kelimesi geçen soru: neden?") == ()   # yalnız 'neden' sayılmaz
    assert all(isinstance(p, str) and p for p in x.CAUSAL_PHRASES)


def _package_with_labels():
    ev = evaluation()
    ev["aciklama"]["etkenler"][1] = {"ozellik": "issizlik_degisim", "ad": "İşsizlik değişimi (başlangıçtan beri)",
                                     "deger": "0", "katki": 0.3}
    ev["aciklama"]["etkenler"][2] = {"ozellik": "loan_purpose", "ad": "Kredi amacı", "deger": "P (Satın alma)",
                                     "katki": 0.2}
    return x.build_package(ev, x.Reference(0.029, 32, 1000))


def test_paket_etiketleri_note_factor_bicimi():
    p = _package_with_labels()
    assert p.labels["borrower_credit_score_at_origination"] == "Kredi skoru (740)"
    assert p.labels["issizlik_degisim"] == "İşsizlik değişimi, başlangıçtan beri (0)"
    assert p.labels["loan_purpose"] == "Kredi amacı (Satın alma)"
    assert len(p.labels) == x.TOP_K


def test_factor_values_written():
    p = _package_with_labels()
    claims = [FactorClaim("borrower_credit_score_at_origination", DECREASES),
              FactorClaim("issizlik_degisim", INCREASES), FactorClaim("loan_purpose", INCREASES)]
    good = ("Model açısından riski en çok azaltan etken kredi skoru (740); artıranlar işsizlik değişimi, "
            "başlangıçtan beri (0) ve Kredi amacı (Satın alma).")
    assert x.factor_values_written(good, claims, p) == ()
    no_value = "Kredi skoru riski azaltıyor; İşsizlik değişimi, başlangıçtan beri (0); Kredi amacı (Satın alma)."
    assert x.factor_values_written(no_value, claims, p) == ("borrower_credit_score_at_origination",)
    old_format = "Kredi skoru (740), İşsizlik değişimi (başlangıçtan beri) (0), Kredi amacı (P (Satın alma))."
    assert x.factor_values_written(old_format, claims, p) == ("issizlik_degisim", "loan_purpose")
    rounded = "Kredi skoru (740,0), İşsizlik değişimi, başlangıçtan beri (0), Kredi amacı (Satın alma)."
    assert x.factor_values_written(rounded, claims, p) == ("borrower_credit_score_at_origination",)
    # ilk 5 dışı kod etiketsiz: burada sayılmaz (etken kontrolü yakalar); tekrar eden kod bir kez
    assert x.factor_values_written(good, claims + [FactorClaim("issizlik_eyalet", INCREASES), claims[0]], p) == ()
