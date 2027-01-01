"""api/domain/verification.py birim testleri: Türkçe sayı biçimleri, yüzde eşdeğerliği, yuvarlama toleransı,
etken kontrolü, kapsama ve serbest metinden etken çıkarma. Veri/model/LLM gerekmez."""
import pytest

from api.domain.verification import (DECREASES, INCREASES, Factor, FactorClaim, allowed_numbers,
                                     check_factors, check_numbers, coverage, extract_numbers,
                                     factors_from_text, verify)

TOP = [Factor("guncel_ltv", "Güncel LTV", 0.30),
       Factor("borrower_credit_score_at_origination", "Kredi skoru", -0.50),
       Factor("faiz_farki", "Faiz farkı (kredi − piyasa)", 0.10),
       Factor("yas", "Kredi yaşı (ay)", 0.20),
       Factor("skor_min", "En düşük borçlu skoru", -0.40)]
NAMES = {f.code: f.name for f in TOP} | {"original_loan_to_value_ratio_ltv": "LTV (başlangıç)",
                                         "issizlik_eyalet": "Eyalet işsizliği", "property_state": "Eyalet"}
PACKAGE = ["36 ay birikimli batma olasılığı: %6,8", "Referans: %2,9", "Kat oranı: 2,3",
           "Güncel LTV: 95", "Kredi tutarı: 250 000", "Etkenler 24. aydaki katkılardır"]


def values(text):
    return [(m.candidates, m.percent) for m in extract_numbers(text)]


# --- sayı ayıklama ------------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("%6,8", [(((6.8, 1),), True)]),
    ("6,8%", [(((6.8, 1),), True)]),
    ("% 6,8", [(((6.8, 1),), True)]),
    ("yüzde 6,8", [(((6.8, 1),), True)]),
    ("2,3 katı", [(((2.3, 1),), False)]),
    ("1.234.567 dolar", [(((1234567.0, 0),), False)]),
    ("250 000 dolar", [(((250000.0, 0),), False)]),
    ("1.234,5", [(((1234.5, 1),), False)]),
    ("1,234.5", [(((1234.5, 1),), False)]),
    ("12,3456", [(((12.3456, 4),), False)]),
])
def test_turkce_ve_ingilizce_bicimler(text, expected):
    assert values(text) == expected


def test_belirsiz_yazimda_iki_aday():
    (m,) = extract_numbers("faiz 6.875")
    assert m.candidates == ((6875.0, 0), (6.875, 3))
    (m,) = extract_numbers("250,000")
    assert m.candidates == ((250000.0, 0), (250.0, 3))


def test_sira_sayisi_ceyrek_ve_tarih():
    assert [m.candidates[0][0] for m in extract_numbers("24. ayda, 2005Q1 kuşağı, 2005–2012 ve 2020-02")] == \
        [24.0, 2005.0, 2005.0, 2012.0, 2020.0, 2.0]


def test_bin_milyon_carpani():
    assert values("250 bin dolar") == [(((250000.0, -3),), False)]
    assert values("2,5 milyon") == [(((2500000.0, -5),), False)]
    assert values("binde 5") == [(((5.0, 0),), False)]


def test_harf_icindeki_rakam_sayilmaz():
    assert extract_numbers("Q1 ve LTV'si") == []


# --- sayı kontrolü ------------------------------------------------------------------------------

ALLOWED = allowed_numbers(PACKAGE)


def test_dogru_metin_gecer():
    text = ("Kredinin 36 ay içinde batma olasılığı %6,8; bu, referansın (%2,9) 2,3 katı. "
            "Güncel LTV 95 ve 24. aydaki katkılara göre riski en çok artıran etken.")
    r = check_numbers(text, ALLOWED)
    assert r.passed and r.total == r.matched == 6


def test_uydurma_sayi_yakalanir():
    r = check_numbers("Batma olasılığı %8,4 ve ortalamanın 3 katı.", ALLOWED)
    assert not r.passed
    assert r.unmatched == ("%8,4", "3")


@pytest.mark.parametrize("text", ["%7", "%6,8", "6,8%", "yüzde 6,8", "0,068", "2 kat", "250.000", "250 bin"])
def test_yuvarlama_yuzde_ve_binlik_esdegerligi(text):
    assert check_numbers(text, ALLOWED).passed, text


@pytest.mark.parametrize("text", ["%6,83", "%6,9", "6,8", "2,4 kat", "250.001", "251 bin"])
def test_verilmeyen_hassasiyet_ve_yanlis_yuvarlama_gecmez(text):
    assert not check_numbers(text, ALLOWED).passed, text


def test_isaret_karsilastirilmaz():
    allowed = allowed_numbers(["Ev fiyatı şoku: %−10", "Faiz şoku: −1 puan"])
    assert check_numbers("ev fiyatlarında %10 düşüş", allowed).passed
    assert check_numbers("faizde 1 puan düşüş", allowed).passed


def test_yuzde_verilen_oran_metinde_kesir():
    allowed = allowed_numbers(["0,068"])         # verilen kesir, metinde yüzde
    assert check_numbers("%6,8", allowed).passed
    assert not check_numbers("6,8", allowed).passed


def test_yuzde_isareti_farkliysa_dogrudan_karsilastirma_yok():
    assert not check_numbers("3 kat", allowed_numbers(["Referans: %2,9"])).passed


# --- etken kontrolü ve kapsama -------------------------------------------------------------------

def test_dogru_etkenler():
    claims = [FactorClaim("guncel_ltv", INCREASES), FactorClaim("borrower_credit_score_at_origination", DECREASES)]
    r = check_factors(claims, TOP, k=5)
    assert r.passed and r.total == r.correct == 2


def test_ilk_k_disi_etken():
    r = check_factors([FactorClaim("issizlik_eyalet", INCREASES)], TOP, k=5)
    assert not r.passed and r.errors == ("İlk 5 etken dışında: issizlik_eyalet",)
    r = check_factors([FactorClaim("skor_min", DECREASES)], TOP, k=3)       # 5. sırada, k=3
    assert r.errors == ("İlk 3 etken dışında: skor_min",)


def test_ters_yon():
    r = check_factors([FactorClaim("guncel_ltv", DECREASES)], TOP, k=5)
    assert r.errors == ("Yön hatası: Güncel LTV (model: artırıyor, metin: azaltıyor)",)
    assert r.correct == 0


def test_celiskili_yon_ve_tekrar():
    r = check_factors([FactorClaim("guncel_ltv", INCREASES), FactorClaim("guncel_ltv", INCREASES)], TOP, k=5)
    assert r.passed and r.total == 1
    r = check_factors([FactorClaim("guncel_ltv", INCREASES), FactorClaim("guncel_ltv", DECREASES)], TOP, k=5)
    assert r.errors == ("Çelişkili yön: Güncel LTV",)


def test_kapsama():
    claims = [FactorClaim("guncel_ltv", INCREASES), FactorClaim("faiz_farki", INCREASES),
              FactorClaim("yas", INCREASES)]            # yas 4. sırada: ilk 3'e girmez
    assert coverage(claims, TOP, n=3) == 2
    assert coverage([], TOP) == 0


def test_verify_birlesik_sonuc():
    text = "Batma olasılığı %9 ve güncel LTV riski artırıyor."
    claims = [FactorClaim("guncel_ltv", INCREASES), FactorClaim("yas", DECREASES)]
    r = verify(text, claims, ALLOWED, TOP, k=5)
    assert not r.passed and not r.numbers.passed and not r.factors.passed
    assert r.coverage == 1 and r.coverage_of == 3
    assert r.errors == ("Doğrulanamayan sayı: %9", "Yön hatası: Kredi yaşı (ay) (model: artırıyor, metin: azaltıyor)")


# --- serbest metinden etken çıkarma ---------------------------------------------------------------

def claims_of(text):
    return {(c.code, c.direction) for c in factors_from_text(text, NAMES)}


def test_ayni_cumlede_iki_yon():
    assert claims_of("Güncel LTV riski artırırken kredi skoru riski azaltıyor.") == {
        ("guncel_ltv", INCREASES), ("borrower_credit_score_at_origination", DECREASES)}


def test_liste_ve_onceki_yon_kelimesi():
    assert claims_of("Model açısından riski en çok artıran etkenler güncel LTV ve faiz farkı.") == {
        ("guncel_ltv", INCREASES), ("faiz_farki", INCREASES)}


def test_liste_ve_sonraki_yon_kelimesi():
    assert claims_of("Güncel LTV, faiz farkı ve kredi yaşı riski artırıyor.") == {
        ("guncel_ltv", INCREASES), ("faiz_farki", INCREASES), ("yas", INCREASES)}


def test_uzun_ad_once_ve_ek_alan_ad():
    # 'Güncel LTV' içindeki 'LTV' ayrıca sayılmaz; 'Eyalet işsizliği' 'Eyalet'ten önce; Türkçe ek ('LTV'nin')
    assert claims_of("Güncel LTV'nin yüksekliği riski artırıyor.") == {("guncel_ltv", INCREASES)}
    assert claims_of("Eyalet işsizliği riski yükseltiyor.") == {("issizlik_eyalet", INCREASES)}
    assert claims_of("Başlangıç LTV riski azaltıyor.") == {("original_loan_to_value_ratio_ltv", DECREASES)}


def test_cumleler_ayri_ve_sira_sayisi_cumle_bolmez():
    text = "Kredi skoru 24. ayda riski azaltıyor. Güncel LTV ise artırıyor."
    assert claims_of(text) == {("borrower_credit_score_at_origination", DECREASES), ("guncel_ltv", INCREASES)}


def test_yonsuz_ad_ve_artis_kelimesi_atlanir():
    assert claims_of("Eyalet işsizliğinde 2 puanlık artış varsayıldı.") == set()
    assert claims_of("Kredi skoru 740.") == set()


def test_buyuk_I_turkce_kucultulur():
    assert claims_of("KREDİ SKORU RİSKİ AZALTIYOR.") == {("borrower_credit_score_at_origination", DECREASES)}


@pytest.mark.parametrize("text, up, down", [
    ("Riski en çok azaltan etkenler kredi skoru (806) ve güncel LTV (46), artıran etken ise kredi yaşı (40).",
     {"yas"}, {"borrower_credit_score_at_origination", "guncel_ltv"}),
    ("Riski en çok artıran etken güncel LTV (58), en çok azaltan etkenler ise kredi skoru (2) ve faiz farkı (0,5) olarak görülüyor.",
     {"guncel_ltv"}, {"borrower_credit_score_at_origination", "faiz_farki"}),
    ("Kredi skoru riski azaltıyor, eyalet (OH) riski artırıyor ve güncel LTV riski azaltıyor.",
     {"property_state"}, {"borrower_credit_score_at_origination", "guncel_ltv"}),
    ("Güncel LTV (61) ve faiz farkı (1) riski en çok azaltan, kredi yaşı (3) ise riski en çok artıran etkenler arasındadır.",
     {"yas"}, {"guncel_ltv", "faiz_farki"}),
    ("Riski en çok artıran etkenler arasında kredi skoru (1) ve güncel LTV (2), azaltan etkenler arasında ise faiz farkı (3) yer alıyor.",
     {"borrower_credit_score_at_origination", "guncel_ltv"}, {"faiz_farki"}),
    ("Riski en çok artıran veya azaltan etkenler arasında kredi skoru riski azaltıyor, güncel LTV riski artırıyor.",
     {"guncel_ltv"}, {"borrower_credit_score_at_origination"}),
    ("Kredi skoru ve güncel LTV riski en çok artıran etkenler arasında yer alırken, faiz farkı riski azaltan etkenler arasındadır.",
     {"borrower_credit_score_at_origination", "guncel_ltv"}, {"faiz_farki"}),
])
def test_iki_yonlu_listeler(text, up, down):
    # Listenin son adı, sonraki parçanın yönünü almamalı (2026-12-30 düzeltmesi)
    assert claims_of(text) == {(c, INCREASES) for c in up} | {(c, DECREASES) for c in down}


def test_yanlis_yon_yakalanmaya_devam_eder():
    # Eşleştirici metinde YAZANI okur: modelin tersini söyleyen not hâlâ hata verir
    claims = factors_from_text("Riski en çok artıran etkenler kredi skoru ve güncel LTV.", NAMES)
    assert len(check_factors(claims, TOP, 5).errors) == 1
