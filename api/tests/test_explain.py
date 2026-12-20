"""POST /loans/explain, referans hesabı, paket ve OpenAI istemcisinin parse/text metotları.
Gerçek OpenAI ÇAĞRILMAZ (sahte LLM); model SAHTE (conftest.SahteModel), veri sentetik.

Sahte model: her ay q = (0,990; 0,004; 0,006) -> 36 ay birikimli batma %12,1, erken %18,2.
İlk 5 etken (mutlak katkı): kredi skoru (−), en düşük borçlu skoru (−), güncel LTV (+), kredi yaşı (+),
borç/gelir eksik (+). Referans testlerde sabit %5,0 -> kat oranı 2,4."""
from types import SimpleNamespace

import httpx2
import openai
import pytest

from api.domain import explain as x
from api.domain.llm import LlmAuthFailed, LlmRateLimited
from api.domain.nesneler import EgriNoktasi, KusakOzeti, VintageSerisi
from api.domain.verification import DECREASES, INCREASES
from api.integration.llm.client import OpenAiClient
from api.main import app
from api.service.bagimliliklar import kredi_modeli, llm_client, portfolio_reference
from api.service.explain_service import ExplainService, PortfolioReference, note_schema
from api.tests.conftest import TIPIK_KREDI

REFERENCE = x.Reference(value=0.05, cohorts=32, loans=688_611)
TOP5 = ["borrower_credit_score_at_origination", "skor_min", "guncel_ltv", "yas", "dti_eksik"]
GOOD_TEXT = ("Bu kredinin 36 ay içinde batma olasılığı %12,1; bu, 2005–2012 kuşaklarının ilk 36 aydaki ağırlıklı "
             "ortalama batma oranının (%5,0) 2,4 katı. Model açısından, 24. aydaki katkılara göre riski en çok "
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
    assert j["dogrulama"] == {"sayilar_gecti": True, "etkenler_gecti": True, "kapsama": 3, "hatalar": []}


def test_uydurma_sayi_yakalanir_metin_yine_doner(llm):
    text = GOOD_TEXT.replace("2,4 katı", "2,4 katı; 12 ay içinde ise %3,7")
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
    for s in ("36 ay içinde batma olasılığı: %12,1", "erken kapanış olasılığı: %18,2", "%5,0", x.REFERENCE_DEFINITION,
              "referansın 2,4 katı (referansın üzerinde)", "24. aydaki SHAP", "Değerlendirme ayı: 2007-01"):
        assert s in text, s
    assert [line.split("|")[0].removeprefix("- kod=").strip() for line in text.splitlines()
            if line.startswith("- kod=")] == TOP5                          # SHAP sırasıyla, numarasız
    assert "0,5" not in text and "0.5" not in text and "0,3" not in text   # katkı sayıları gitmez
    assert "neden" in instructions and "24. aydaki" in instructions and "36 ay birikimli" in instructions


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
    text = ("36 ay içinde batma olasılığı %6,8, referansın (%2,9) 2,3 katı. Model açısından güncel LTV ve faiz farkı "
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

def test_paket_sok_satiri_ve_uyarilar():
    p = x.build_package(evaluation(shocks=(2, -10, 0.5), warnings=["LTV eğitimdeki %1–%99 aralığının dışında"]),
                        x.Reference(0.029, 32, 1000))
    assert "eyalet işsizliği +2 puan, ev fiyatı %10 düşüş, piyasa faizi +0,5 puan" in p.text
    assert "değer=0,5 |" in p.text                                       # evaluate "0.5" verir
    assert "UYARILAR\n- LTV eğitimdeki" in p.text
    assert p.probability == pytest.approx(0.068) and p.ratio == pytest.approx(0.068 / 0.029)
    from api.domain.verification import check_numbers
    assert check_numbers("Ev fiyatlarında %10 düşüş ve işsizlikte 2 puan artış varsayımıyla %6,8.", p.allowed).passed
    assert not check_numbers("İlk 3 etken", p.allowed).passed           # sıra numarası pakette yok


@pytest.mark.parametrize("value, expected", [(0.068, "%6,8"), (0.12144, "%12,1"), (0.0042, "%0,42"),
                                             (0.05, "%5,0"), (0.0, "%0,00")])
def test_format_percent(value, expected):
    assert x.format_percent(value) == expected


@pytest.mark.parametrize("value, expected", [("0.5", "0,5"), ("6.25", "6,25"), ("250 000", "250 000"),
                                             ("80", "80"), ("CA (California)", "CA (California)"), ("evet", "evet")])
def test_turkish_value(value, expected):
    assert x.turkish_value(value) == expected


def test_format_ratio_ve_karsilastirma():
    assert x.format_ratio(2.36) == "2,4" and x.format_ratio(0.05) == "0,05"
    assert x.comparison(1.5) == "referansın üzerinde" and x.comparison(0.5) == "referansın altında"
    assert x.comparison(1.05) == x.comparison(0.95) == "referansa yakın"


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
