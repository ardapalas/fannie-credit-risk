"""build_dataset.kredi_ay_olustur: yas, y etiketi ve satir eleme (sizinti dersleri 2 ve 3)."""
import pandas as pd
import pytest

import build_dataset
from prepare_data import sonuclar


@pytest.fixture
def kredi_ay(con, ham_yaz, veri_dizini):
    """Ham satirlar -> sonuclar() -> kredi-ay tablosu: [(ay, yas, y), ...] (tek kredi 'A')."""
    def kur(*satirlar):
        p = ham_yaz(*[("A", *s) for s in satirlar])
        sonuclar(con, p).to_parquet(veri_dizini / "tum_krediler.parquet", index=False)
        build_dataset.kredi_ay_olustur(con)
        t = con.sql(f"SELECT * FROM '{build_dataset.KREDI_AY}' ORDER BY ay").df()
        return [(pd.Timestamp(s.ay).strftime("%Y-%m"), None if pd.isna(s.yas) else int(s.yas), int(s.y))
                for s in t.itertuples()]
    return kur


# Satir: (ay, gecikme, sifir bakiye kodu, loan_age, origination_date)
def test_kapanis_ayinda_bos_loan_age_yasi_baslangictan_hesaplanir(kredi_ay):
    assert kredi_ay(("032007", "0", None, "1"), ("042007", "0", None, "2"), ("052007", None, "01", None)) == [
        ("2007-03", 1, 0), ("2007-04", 2, 0), ("2007-05", 3, 2)]


def test_arada_ay_eksikse_de_yas_takvimden_hesaplanir(kredi_ay):
    assert kredi_ay(("112007", "0", None, "5"), ("022008", None, "01", None)) == [
        ("2007-11", 5, 0), ("2008-02", 8, 2)]


def test_loan_age_varsa_origination_date_kullanilmaz(kredi_ay):
    # origination_date'e gore yas 1 olurdu; loan_age'den bulunan baslangic gecerli
    assert kredi_ay(("042007", "0", None, "0", "022007")) == [("2007-04", 0, 0)]


@pytest.mark.parametrize("kod, y", [("01", 2), ("09", 1)])
def test_tek_satirli_kredide_origination_date_arti_1_ay_yedegi(kredi_ay, kod, y):
    assert kredi_ay(("052007", None, kod, None, "022007")) == [("2007-05", 2, y)]


def test_yas_eksi_1_satiri_atilir(kredi_ay):
    assert kredi_ay(("012007", "0", None, "-1"), ("022007", "0", None, "0"), ("032007", "0", None, "1")) == [
        ("2007-02", 0, 0), ("2007-03", 1, 0)]


@pytest.mark.parametrize("gecikme, kod, y", [(None, "01", 2), (None, "03", 1), ("3", None, 1)])
def test_negatif_yasli_olay_satiri_atilmaz(kredi_ay, gecikme, kod, y):
    # origination_date ile ayni ay -> baslangic bir ay sonra -> yas -1
    assert kredi_ay(("022007", gecikme, kod, None, "022007")) == [("2007-02", -1, y)]


@pytest.mark.parametrize("kod", [None, "01"], ids=["acik", "olayli"])
def test_baslangici_hic_bulunamayan_kredi_atilir(kredi_ay, kod):
    # Bilinen tek istisna: yasi hesaplanamayan kredi, olay satiri olsa da tumuyle atilir
    assert kredi_ay(("052007", "0", kod, None, None)) == []


def test_batma_ayindan_sonraki_satirlar_yok(kredi_ay):
    assert kredi_ay(("012008", "2", None, "10"), ("022008", "3", None, "11"), ("032008", "4", None, "12"),
                    ("042008", None, "09", None)) == [("2008-01", 10, 0), ("2008-02", 11, 1)]


def test_kesimden_sonraki_satirlar_yok_ve_sansurlu_kredide_y_hep_0(kredi_ay):
    assert kredi_ay(("012020", "0", None, "10"), ("022020", "0", None, "11"), ("032020", "2", None, "12"),
                    ("042020", "3", None, "13")) == [("2020-01", 10, 0), ("2020-02", 11, 0)]
