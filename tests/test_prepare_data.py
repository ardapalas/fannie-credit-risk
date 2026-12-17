"""prepare_data: kredi sonuclari (sonuclar) ve eksik veri kurallari (eksikleri_isle)."""
import numpy as np
import pandas as pd
import pytest

from prepare_data import eksikleri_isle, sonuclar

B = "borrower_credit_score_at_origination"
C = "co_borrower_credit_score_at_origination"
LTV = "original_loan_to_value_ratio_ltv"
CLTV = "original_combined_loan_to_value_ratio_cltv"
MI = "mortgage_insurance_percentage"


# ------------------------------------------------------------------ sonuclar
@pytest.fixture
def sonuc(con, ham_yaz):
    """Tek kredinin (ay, gecikme, kod) satirlarindan (olay, olay_ay)."""
    def hesapla(*aylar):
        s = sonuclar(con, ham_yaz(*[("A", *a) for a in aylar]))
        assert len(s) == 1
        return s["olay"].iloc[0], s["olay_ay"].iloc[0].strftime("%Y-%m")
    return hesapla


def test_90_gun_gecikme_batti_tarih_ilk_90_ayi(sonuc):
    assert sonuc(("012008", "0"), ("022008", "2"), ("032008", "3"), ("042008", "4")) == ("batti", "2008-03")


def test_60_gun_gecikme_batma_degil(sonuc):
    assert sonuc(("012008", "1"), ("022008", "2"), ("032008", "0")) == ("sansurlu", "2008-03")


def test_90dan_sonra_duzelip_erken_kapatan_yine_batti(sonuc):
    assert sonuc(("012008", "3"), ("022008", "0"), ("032008", None, "01")) == ("batti", "2008-01")


def test_gecikme_bilinmiyor_batma_sayilmaz(sonuc):
    assert sonuc(("012008", "XX"), ("022008", "0")) == ("sansurlu", "2008-02")


@pytest.mark.parametrize("kod", ["02", "03", "09", "15"])
def test_90a_dusmeden_zararli_kapanis_batti_tarih_kapanis_ayi(sonuc, kod):
    assert sonuc(("012008", "0"), ("022008", "1"), ("032008", None, kod)) == ("batti", "2008-03")


def test_90dan_sonra_zararli_kapanista_tarih_ilk_90_ayi(sonuc):
    assert sonuc(("012008", "3"), ("022008", "4"), ("032008", None, "09")) == ("batti", "2008-01")


def test_kod_01_erken_kapatti(sonuc):
    assert sonuc(("012008", "0"), ("022008", "0"), ("032008", None, "01")) == ("erken_kapatti", "2008-03")


@pytest.mark.parametrize("kod", ["06", "16"])
def test_diger_kapanis_kodlari_sansurlu(sonuc, kod):
    assert sonuc(("012008", "0"), ("022008", None, kod)) == ("sansurlu", "2008-02")


def test_acik_kredi_sansurlu(sonuc):
    assert sonuc(("012008", "0"), ("022008", "0")) == ("sansurlu", "2008-02")


@pytest.mark.parametrize("son_satir", [("052020", "3"), ("052020", None, "01"), ("052020", None, "09")],
                         ids=["90+", "erken", "zararli"])
def test_kesimden_sonraki_olay_sansurlu_ve_tarih_kesime_kirpilir(sonuc, son_satir):
    assert sonuc(("012020", "0"), ("022020", "0"), ("032020", "1"), son_satir) == ("sansurlu", "2020-02")


@pytest.mark.parametrize("satir, olay", [(("022020", "3"), "batti"), (("022020", None, "01"), "erken_kapatti"),
                                         (("022020", None, "03"), "batti")], ids=["90+", "erken", "zararli"])
def test_tam_kesim_ayindaki_olay_sayilir(sonuc, satir, olay):
    assert sonuc(("012020", "0"), satir) == (olay, "2020-02")


def test_krediler_birbirine_karismaz(con, ham_yaz):
    p = ham_yaz(("A", "012008", "0"), ("B", "012008", "3"), ("A", "022008", None, "01"), ("B", "022008", "4"))
    assert sonuclar(con, p).set_index("kredi_id")["olay"].to_dict() == {"A": "erken_kapatti", "B": "batti"}


# ------------------------------------------------------------- eksikleri_isle
def isle(**degisen):
    satir = {B: 720.0, C: np.nan, LTV: 75.0, CLTV: 75.0, MI: np.nan, "number_of_borrowers": 1.0,
             "debt_to_income_dti": 35.0, "first_time_home_buyer_indicator": "N", "mortgage_insurance_type": None}
    return eksikleri_isle(pd.DataFrame([{**satir, **degisen}])).iloc[0]


@pytest.mark.parametrize("ltv, mi, beklenen_mi, mi_eksik", [
    (75.0, np.nan, 0.0, 0),
    (80.0, np.nan, 0.0, 0),        # sinir: 80 dahil
    (81.0, np.nan, np.nan, 1),     # bos kalir (ortanca modelde), isaretlenir
    (95.0, 30.0, 30.0, 0),
])
def test_sigorta_kurali(ltv, mi, beklenen_mi, mi_eksik):
    d = isle(**{LTV: ltv, MI: mi})
    np.testing.assert_equal(d[MI], beklenen_mi)
    assert d["mi_eksik"] == mi_eksik


@pytest.mark.parametrize("borclu, ortak_skor, var, eksik", [
    (1.0, np.nan, 0, 0),           # ortak borclu yok: eksik sayilmaz
    (np.nan, np.nan, 0, 0),
    (2.0, np.nan, 1, 1),
    (2.0, 700.0, 1, 0),
])
def test_ortak_skor_eksik(borclu, ortak_skor, var, eksik):
    d = isle(**{"number_of_borrowers": borclu, C: ortak_skor})
    assert (d["ortak_borclu_var"], d["ortak_skor_eksik"]) == (var, eksik)


@pytest.mark.parametrize("skor, ortak, beklenen", [
    (720.0, 680.0, 680.0), (680.0, 720.0, 680.0), (720.0, np.nan, 720.0), (np.nan, 690.0, 690.0),
    (np.nan, np.nan, np.nan),
])
def test_skor_min_iki_skorun_kucugu(skor, ortak, beklenen):
    np.testing.assert_equal(isle(**{B: skor, C: ortak})["skor_min"], beklenen)


@pytest.mark.parametrize("cltv, beklenen", [(np.nan, 70.0), (90.0, 90.0)])
def test_cltv_bossa_ltv(cltv, beklenen):
    assert isle(**{LTV: 70.0, CLTV: cltv})[CLTV] == beklenen


def test_skor_ve_dti_doldurulmaz_sadece_isaretlenir():
    d = isle(**{B: np.nan, "debt_to_income_dti": np.nan})
    assert (d["skor_eksik"], d["dti_eksik"]) == (1, 1)
    assert np.isnan(d[B]) and np.isnan(d["debt_to_income_dti"])


def test_kategorik_bosluklar_ve_atilan_ortak_skor():
    d = isle(first_time_home_buyer_indicator=None)
    assert (d["first_time_home_buyer_indicator"], d["mortgage_insurance_type"]) == ("U", "yok")
    assert C not in d.index
