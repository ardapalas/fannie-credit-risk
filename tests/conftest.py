"""Veri hatti ve model kodu testleri: elle kurulmus birkac satirlik SENTETIK veri.
Gercek Fannie verisi ve model dosyasi kullanilmaz; DuckDB dosyalari pytest'in gecici dizinine yazilir."""
import duckdb
import pandas as pd
import pytest

import build_dataset
import prepare_data
import stres


@pytest.fixture(autouse=True)
def veri_dizini(tmp_path, monkeypatch):
    """Butun veri yollarini gecici dizine cevirir: hicbir test gercek data/ klasorune dokunamaz."""
    for modul in (prepare_data, build_dataset, stres):
        monkeypatch.setattr(modul, "ISLENMIS", tmp_path)
    monkeypatch.setattr(prepare_data, "HAM", tmp_path)
    for ad, dosya in [("RAW", "*_raw.parquet"), ("KREDI", "tum_krediler.parquet"), ("MAKRO", "makro.parquet"),
                      ("KREDI_AY", "kredi_ay.parquet"), ("EGITIM", "egitim_seti.parquet")]:
        monkeypatch.setattr(build_dataset, ad, (tmp_path / dosya).as_posix())
    return tmp_path


@pytest.fixture
def con():
    with duckdb.connect() as c:
        yield c


@pytest.fixture
def ham_yaz(veri_dizini):
    """Ham kredi-ay satirlarini (Fannie'deki gibi hepsi metin) parquet'e yazar, yolunu dondurur.
    Satir: (kredi_id, 'AAYYYY', gecikme, sifir bakiye kodu, loan_age, origination_date);
    sondaki alanlar verilmezse bos."""
    def yaz(*satirlar):
        yol = veri_dizini / "sentetik_raw.parquet"
        sutunlar = ["loan_identifier", "monthly_reporting_period", "current_loan_delinquency_status",
                    "zero_balance_code", "loan_age", "origination_date"]
        pd.DataFrame([s + (None,) * (6 - len(s)) for s in satirlar], columns=sutunlar,
                     dtype="string").to_parquet(yol, index=False)
        return yol.as_posix()
    return yaz
