"""POST /ask testleri. Gerçek OpenAI ÇAĞRILMAZ: sahte LLM önceden yazılmış cevaplar verir.
Veri: conftest.py'deki sentetik toplulaştırılmış tablolar (CA 2007 batma 0,2; VI 2007 gizli ...)."""
import json
from types import SimpleNamespace

import httpx2
import openai
import pytest

from api.domain import ask
from api.domain.ask import Category
from api.integration.llm.client import OpenAiClient, ToolCall, Turn
from api.main import app
from api.service.bagimliliklar import llm_client


class FakeConversation:
    def __init__(self, turns):
        self.turns = list(turns)
        self.tool_results: list[tuple[str, dict]] = []
        self.steps = 0

    def step(self, tools):
        self.steps += 1
        assert tools is ask.TOOLS
        return self.turns.pop(0) if self.turns else Turn(text="")

    def add_tool_result(self, call_id, result):
        self.tool_results.append((call_id, result))


class FakeLlm:
    """OpenAiClient ile aynı arayüz. category: sınıflandırma sonucu; turns: araç döngüsü cevapları."""

    def __init__(self, category=Category.data, turns=(), error=None):
        self.category, self.turns, self.error = category, turns, error
        self.classify_messages = None
        self.conv = None

    def classify(self, instructions, messages):
        if self.error:
            raise self.error
        self.classify_messages = messages
        return self.category

    def conversation(self, instructions, messages):
        self.conv = FakeConversation(self.turns)
        return self.conv


@pytest.fixture
def llm(istemci):
    """Her test kendi sahte LLM'ini kurar: llm(FakeLlm(...)) -> istemci."""
    def kur(sahte):
        app.dependency_overrides[llm_client] = lambda: sahte
        return istemci
    yield kur
    app.dependency_overrides.pop(llm_client, None)


def call(name, **args):
    return ToolCall(call_id=f"c_{name}", name=name, arguments=args)


def sor(c, soru="soru", history=()):
    return c.post("/ask", json={"question": soru, "history": list(history)})


# --- sabit mesajlı kategoriler ------------------------------------------------------------------

@pytest.mark.parametrize("kategori", [Category.loan, Category.off_topic, Category.no_data])
def test_sabit_mesajli_kategoriler_llm_metni_kullanmaz(llm, kategori):
    sahte = FakeLlm(category=kategori)
    r = sor(llm(sahte))
    assert r.status_code == 200
    j = r.json()
    assert j["category"] == kategori.value
    assert j["answer"] == ask.MESSAGES[kategori]
    assert j["sources"] == []
    assert j["link"] == ("/kredi" if kategori == Category.loan else None)
    assert sahte.conv is None                       # araç döngüsü hiç başlamadı


# --- data: araç döngüsü -----------------------------------------------------------------------------

def test_data_araci_cagirir_cevap_ve_kaynak_doner(llm):
    sahte = FakeLlm(turns=[Turn("", [call("state_summary", state="ca", year=2007)]),
                           Turn("2007'de Kaliforniya'da verilen kredilerin %20,0'si batmış.")])
    j = sor(llm(sahte)).json()
    assert j["category"] == "data"
    assert j["answer"].startswith("2007'de Kaliforniya")
    assert j["sources"] == [{"tool": "state_summary", "args": {"state": "ca", "year": 2007},
                             "rows": [{"eyalet": "CA", "yil": 2007, "kredi_sayisi": 500, "batti_orani": 0.2,
                                       "gizli": False}]}]
    call_id, sonuc = sahte.conv.tool_results[0]       # modele giden araç sonucu
    assert call_id == "c_state_summary" and sonuc["rows"][0]["batti_orani"] == 0.2


def test_no_data_tokeni_sabit_mesaja_doner(llm):
    sahte = FakeLlm(turns=[Turn("", [call("cohort_summary", quarter="2007Q1")]), Turn(ask.NO_DATA_TOKEN)])
    j = sor(llm(sahte)).json()
    assert j["category"] == "no_data" and j["answer"] == ask.MESSAGES[Category.no_data]


def test_arac_cagirmadan_yazilan_cevap_kabul_edilmez(llm):
    """Sayılar veriden gelmeli: model araç çağırmadan cevap yazarsa no_data."""
    j = sor(llm(FakeLlm(turns=[Turn("Batma oranı %12.")]))).json()
    assert j["category"] == "no_data"


def test_tur_siniri_asilirsa_no_data(llm):
    sahte = FakeLlm(turns=[Turn("", [call("model_metrics", split=None)])] * 10)
    j = sor(llm(sahte)).json()
    assert j["category"] == "no_data"
    assert sahte.conv.steps == ask.MAX_TOOL_ROUNDS


def test_hatali_arac_sonucu_kaynaklara_girmez(llm):
    sahte = FakeLlm(turns=[Turn("", [call("cohort_summary", quarter="2015Q1")]), Turn(ask.NO_DATA_TOKEN)])
    j = sor(llm(sahte)).json()
    assert j["sources"] == []
    assert "2015Q1 yok" in sahte.conv.tool_results[0][1]["error"]


def test_gecmis_siniflandiriciya_gider(llm):
    sahte = FakeLlm(category=Category.off_topic)
    gecmis = [{"role": "user", "content": "FL 2007?"}, {"role": "assistant", "content": "%31"}]
    sor(llm(sahte), "peki 2008?", gecmis)
    assert sahte.classify_messages == gecmis + [{"role": "user", "content": "peki 2008?"}]


# --- araçlar (sahte LLM üzerinden, gerçek servis + sentetik DB) -----------------------------------

def arac_sonucu(llm, ad, **args):
    sahte = FakeLlm(turns=[Turn("", [call(ad, **args)]), Turn(ask.NO_DATA_TOKEN)])
    sor(llm(sahte))
    return sahte.conv.tool_results[0][1]


def test_stres_senaryosu_izgaraya_yuvarlar(llm):
    s = arac_sonucu(llm, "stress_scenario", unemployment=2.9, house_price=-10, rate=0)
    assert s["kullanilan"] == {"issizlik": 2.0, "ev_fiyati": -10.0, "faiz": 0.0}
    assert [r["ay"] for r in s["rows"]] == [12, 24, 36]
    assert s["rows"][-1]["birikimli_batma"] == pytest.approx(0.036)     # sentetik: 0,001 x ay


def test_stres_senaryosu_aralik_disi_ve_hesaplanmamis(llm):
    assert "aralık dışı" in arac_sonucu(llm, "stress_scenario", unemployment=9, house_price=0, rate=0)["error"]
    assert "hesaplanmamış" in arac_sonucu(llm, "stress_scenario", unemployment=6, house_price=-30,
                                          rate=-1)["error"]


def test_gizli_eyalet_hucresi_gizli_doner(llm):
    s = arac_sonucu(llm, "state_summary", state="VI", year=None)
    assert s["rows"] == [{"eyalet": "VI", "yil": 2007, "kredi_sayisi": None, "batti_orani": None, "gizli": True}]


def test_eyalet_araci_dogrulama(llm):
    assert "en az biri" in arac_sonucu(llm, "state_summary", state=None, year=None)["error"]
    assert "bilinmeyen" in arac_sonucu(llm, "state_summary", state="ZZ", year=None)["error"]
    assert "2020 yok" in arac_sonucu(llm, "state_summary", state=None, year=2020)["error"]


def test_vintage_egrisi_seri_filtresi_ve_son_nokta(llm):
    s = arac_sonucu(llm, "vintage_curve", quarter="2009Q1", event="batti", series="lgbm")
    # sentetik yaşlar 0,1,2 -> 12'nin katı olan 0 + son nokta 2
    assert s["rows"] == [{"seri": "lgbm", "yas_ay": 0, "birikimli_oran": 0.0},
                         {"seri": "lgbm", "yas_ay": 2, "birikimli_oran": 0.02}]


def test_makro_serisi(llm):
    s = arac_sonucu(llm, "macro_series", state="ca", start="2008-01", end="2008-03")
    assert [r["ay"] for r in s["rows"]] == ["2008-01", "2008-02", "2008-03"]
    assert "en fazla" in arac_sonucu(llm, "macro_series", state="CA", start="2006-01", end="2020-12")["error"]
    assert "YYYY-MM" in arac_sonucu(llm, "macro_series", state="CA", start="2008", end="2008-13")["error"]
    assert "kayıt yok" in arac_sonucu(llm, "macro_series", state="FL", start="2008-01", end="2008-02")["error"]


def test_bilinmeyen_arac_ve_yanlis_argumanlar(llm):
    assert "bilinmeyen araç" in arac_sonucu(llm, "drop_table")["error"]
    assert "olmalı" in arac_sonucu(llm, "cohort_summary", ceyrek="2007Q1")["error"]
    sahte = FakeLlm(turns=[Turn("", [ToolCall("c1", "cohort_summary", None)]), Turn(ask.NO_DATA_TOKEN)])
    sor(llm(sahte))
    assert "JSON" in sahte.conv.tool_results[0][1]["error"]


# --- hata durumları (arayüzde ErrorPopup) ----------------------------------------------------------

def test_anahtar_yoksa_503(llm):
    r = sor(llm(None))
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "llm_not_configured"


@pytest.mark.parametrize("hata, kod, durum", [(ask.LlmAuthFailed(), "llm_auth_failed", 503),
                                              (ask.LlmUnreachable(), "llm_unreachable", 503),
                                              (ask.LlmRateLimited(), "llm_rate_limited", 429)])
def test_llm_hatalari_kodla_doner(llm, hata, kod, durum):
    r = sor(llm(FakeLlm(error=hata)))
    assert r.status_code == durum
    assert r.json()["detail"] == {"code": kod, "message": hata.message}


@pytest.mark.parametrize("govde", [{"question": ""}, {"question": "x" * 501},
                                   {"question": "x", "history": [{"role": "user", "content": "a"}] * 7},
                                   {"question": "x", "history": [{"role": "system", "content": "a"}]}])
def test_gecersiz_istek_422(llm, govde):
    assert llm(FakeLlm()).post("/ask", json=govde).status_code == 422


# --- OpenAI istemcisi (sahte SDK; ağ yok) ----------------------------------------------------------

def _istemci(create=None, parse=None):
    c = OpenAiClient(api_key="test", model="gpt-6.1-terra", timeout=1)
    c.sdk = SimpleNamespace(responses=SimpleNamespace(create=create, parse=parse))
    return c


def _firlat(hata):
    def f(**_):
        raise hata
    return f


_REQ = httpx2.Request("POST", "https://api.openai.com/v1/responses")


@pytest.mark.parametrize("hata, beklenen", [
    (openai.AuthenticationError("x", response=httpx2.Response(401, request=_REQ), body=None), ask.LlmAuthFailed),
    (openai.RateLimitError("x", response=httpx2.Response(429, request=_REQ), body=None), ask.LlmRateLimited),
    (openai.APIConnectionError(request=_REQ), ask.LlmUnreachable),
    (openai.APITimeoutError(request=_REQ), ask.LlmUnreachable),
    (openai.InternalServerError("x", response=httpx2.Response(500, request=_REQ), body=None), ask.LlmError),
])
def test_istemci_sdk_hatalarini_cevirir(hata, beklenen):
    with pytest.raises(beklenen):
        _istemci(parse=_firlat(hata)).classify("i", [])
    with pytest.raises(beklenen):
        _istemci(create=_firlat(hata)).conversation("i", []).step([])


def test_istemci_function_call_ayristirir_ve_gecmisi_tutar():
    cikti = [SimpleNamespace(type="reasoning"),
             SimpleNamespace(type="function_call", call_id="c1", name="cohort_summary", arguments='{"quarter": null}'),
             SimpleNamespace(type="function_call", call_id="c2", name="model_metrics", arguments="{bozuk")]
    gonderilen = []

    def create(**kw):
        gonderilen.append(list(kw["input"]))
        return SimpleNamespace(status="completed", output=cikti, output_text="")

    conv = _istemci(create=create).conversation("i", [{"role": "user", "content": "soru"}])
    turn = conv.step([])
    assert turn.tool_calls == [ToolCall("c1", "cohort_summary", {"quarter": None}),
                               ToolCall("c2", "model_metrics", None)]
    conv.add_tool_result("c1", {"rows": [{"oran": "%5"}]})
    conv.step([])
    ikinci = gonderilen[1]
    assert ikinci[1:4] == cikti                          # reasoning dahil model çıktısı geri gönderildi
    assert ikinci[4] == {"type": "function_call_output", "call_id": "c1",
                         "output": json.dumps({"rows": [{"oran": "%5"}]}, ensure_ascii=False)}


def test_istemci_ret_ve_yarim_cevap():
    ret = SimpleNamespace(status="completed", output_parsed=None,
                          output=[SimpleNamespace(type="message", content=[SimpleNamespace(type="refusal")])])
    assert _istemci(parse=lambda **_: ret).classify("i", []) == Category.off_topic
    yarim = SimpleNamespace(status="incomplete", output_parsed=None, output=[])
    assert _istemci(parse=lambda **_: yarim).classify("i", []) == Category.no_data
    tamam = SimpleNamespace(status="completed", output=[],
                            output_parsed=SimpleNamespace(category=Category.loan))
    assert _istemci(parse=lambda **_: tamam).classify("i", []) == Category.loan
