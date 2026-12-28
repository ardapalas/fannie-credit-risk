"""POST /loans/evaluate ve GET /loans/options testleri (SAHTE model + sentetik veri)."""
import pytest

from api.service.bagimliliklar import kredi_modeli
from api.tests.conftest import SAHTE_Q, TIPIK_KREDI


def degerlendir(istemci, **degisiklik):
    return istemci.post("/loans/evaluate", json={**TIPIK_KREDI, **degisiklik})


# ------------------------------------------------------------------ yanit semasi ve hesap
def test_evaluate_sema_ve_zincir(istemci):
    r = degerlendir(istemci)
    assert r.status_code == 200
    j = r.json()
    assert set(j) == {"ozet", "egri", "aciklama", "uyarilar", "varsayimlar", "not"}
    assert [o["ay"] for o in j["ozet"]] == [12, 36, 60]
    assert len(j["egri"]) == 60 and j["egri"][0]["ay"] == 1
    # Yarisan risk zinciri: sabit q ile CIF_batma(t) = q_b * (1 - q0^t) / (1 - q0)
    q0, qb, qe = SAHTE_Q
    for o in j["ozet"]:
        t = o["ay"]
        assert o["batma"] == pytest.approx(qb * (1 - q0 ** t) / (1 - q0), rel=1e-12)
        assert o["erken"] == pytest.approx(qe * (1 - q0 ** t) / (1 - q0), rel=1e-12)
    e = j["egri"][-1]
    assert e["batma"] + e["erken"] + e["acik"] == pytest.approx(1.0)
    assert e["aylik_batma"] == pytest.approx(qb)
    assert "araştırma prototipidir" in j["not"] and "2005–2012" in j["not"]


def test_evaluate_aciklama_en_etkili_8(istemci):
    a = degerlendir(istemci).json()["aciklama"]
    assert a["ay"] == 24 and "HAM skor" in a["birim"]
    katkilar = [abs(x["katki"]) for x in a["etkenler"]]
    assert len(katkilar) == 8 and katkilar == sorted(katkilar, reverse=True)
    adlar = {x["ozellik"]: x for x in a["etkenler"]}
    assert adlar["borrower_credit_score_at_origination"]["ad"] == "Kredi skoru"
    assert adlar["dti_eksik"]["deger"] == "evet"
    assert "original_upb" not in adlar          # en kucuk katki ilk 8'e girmez


def test_evaluate_modele_dogru_girdi(istemci, sahte_model):
    degerlendir(istemci, ev_fiyati_degisim=-20, issizlik_artis=2, mi_tipi="yok", ortak_borclu_skoru=None)
    c = sahte_model.son_cagri
    assert c["soklar"] == {"issizlik_artis": 2, "ev_fiyati_degisim": -0.2, "faiz_degisim": 0}  # yuzde -> oran
    assert (c["ufuk"], c["gecis"], c["aciklama"]) == (60, 12, 24)
    assert str(c["degerlendirme"].date()) == "2007-01-01" and c["baslangic"] == c["degerlendirme"]  # yeni kredi
    ham = c["ham"].iloc[0]
    assert ham["mortgage_insurance_type"] is None    # "yok" -> eksikleri_isle'nin doldurdugu bos deger
    assert ham["borrower_credit_score_at_origination"] == 720 and ham["property_state"] == "CA"


# ------------------------------------------------------------------ dogrulama (422)
@pytest.mark.parametrize("degisiklik", [
    {"kredi_skoru": 900}, {"kredi_skoru": 250}, {"faiz": 20}, {"faiz": 0.5}, {"ltv": 0},
    {"eyalet": "XX"}, {"kredi_amaci": "Z"}, {"konut_tipi": "AP"}, {"mi_tipi": "3"},
    {"cltv": 70},                                     # cltv < ltv
    {"ortak_borclu_skoru": 700},                      # tek borcluda ortak skor
    {"degerlendirme_ay": "2020-13"}, {"degerlendirme_ay": "2020/02"},
    {"ev_fiyati_degisim": -40}, {"issizlik_artis": 8}, {"faiz_degisim": 2},
    {"bilinmeyen_alan": 1},                           # extra=forbid
])
def test_evaluate_gecersiz_girdi_422(istemci, degisiklik):
    assert degerlendir(istemci, **degisiklik).status_code == 422


def test_evaluate_makro_disi_ay_422(istemci):
    r = degerlendir(istemci, degerlendirme_ay="2003-01")     # sentetik makro 2006-01'de basliyor
    assert r.status_code == 422 and "2006-01" in r.json()["detail"]


def test_evaluate_zorunlu_alan_eksik_422(istemci):
    girdi = {k: v for k, v in TIPIK_KREDI.items() if k != "kredi_skoru"}
    assert istemci.post("/loans/evaluate", json=girdi).status_code == 422


# ------------------------------------------------------------------ uyarilar
def test_evaluate_tipik_kredide_uyari_yok(istemci):
    assert degerlendir(istemci).json()["uyarilar"] == []


def test_evaluate_uyarilar(istemci):
    u = " | ".join(degerlendir(istemci, ltv=99, cltv=99, mi_yuzdesi=30).json()["uyarilar"])
    assert "%97" in u                                          # LTV > 97
    u = " | ".join(degerlendir(istemci, kredi_skoru=560).json()["uyarilar"])
    assert "Kredi skoru (560)" in u and "587" in u            # egitim %1-%99 disi
    u = " | ".join(degerlendir(istemci, konut_tipi="MH", oturma_durumu="I", kredi_amaci="C").json()["uyarilar"])
    assert "30'dan az" in u                                    # nadir kombinasyon
    u = " | ".join(degerlendir(istemci, issizlik_artis=2, ev_fiyati_degisim=-10).json()["uyarilar"])
    assert "Şok uygulandı" in u and "işsizlik +2" in u and "ev fiyatı -10%" in u
    u = " | ".join(degerlendir(istemci, borc_gelir=None).json()["uyarilar"])
    assert "Borç / gelir boş" in u
    u = " | ".join(degerlendir(istemci, degerlendirme_ay="2020-02").json()["uyarilar"])
    assert "2005–2012" in u                                    # egitim donemi disi


# ------------------------------------------------------------------ model yok -> 503
def test_evaluate_model_yoksa_503(istemci, sahte_model):
    from api.main import app
    app.dependency_overrides[kredi_modeli] = lambda: None
    try:
        r = degerlendir(istemci)
        assert r.status_code == 503 and "model" in r.json()["detail"]
        assert istemci.get("/health").json()["model_yuklendi"] is False
    finally:
        app.dependency_overrides[kredi_modeli] = lambda: sahte_model


# ------------------------------------------------------------------ /loans/options
def test_options(istemci):
    r = istemci.get("/loans/options")
    assert r.status_code == 200
    j = r.json()
    assert {s["kod"] for s in j["kodlar"]["kredi_amaci"]} == {"P", "C", "R", "U"}
    assert len(j["eyaletler"]) == 54 and "CA" in j["eyaletler"]
    assert j["araliklar"]["kredi_skoru"] == {"en_az": 300, "en_cok": 850}
    assert j["araliklar"]["ortak_borclu_skoru"] == {"en_az": 300, "en_cok": 850}   # bos olabilen alan
    assert j["egitim_araliklari"]["ltv"] == {"p01": 20, "p99": 95}
    assert j["makro_aylar"] == {"ilk": "2006-01", "son": "2020-12", "varsayilan": "2012-12"}                # modelin gordugu donem
    # yalniz kodlar: kredi sayisi yayimlanmaz
    assert j["kombinasyonlar"] == [{"konut_tipi": "SF", "oturma_durumu": "P", "kredi_amaci": "P"}]
    assert "araştırma prototipidir" in j["not"]
    # ornek kredi semadan gecmeli
    assert istemci.post("/loans/evaluate", json=j["ornek_kredi"]).status_code == 200


def test_options_varsayilan_ay_uyari_uretmez(istemci):
    ay = istemci.get("/loans/options").json()["makro_aylar"]["varsayilan"]
    r = degerlendir(istemci, degerlendirme_ay=ay)
    assert r.status_code == 200 and r.json()["uyarilar"] == []
