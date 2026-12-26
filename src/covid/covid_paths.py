"""COVID deneyinin ortak yollari, tarihleri ve kredi gruplari (test sonrasi, kesif amacli).

Mevcut veri hatti ve model kodu KOPYALANMAZ ve DEGISMEZ: import edilir, yol/tarih sabitleri redirected()
ile yalnizca cagri suresince yonlendirilir. data/processed ve models SADECE okunur.
"""
from contextlib import contextmanager
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT / "src" / "data", ROOT / "src" / "model"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

RAW_ZIPS = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"          # salt okunur
COVID = ROOT / "data" / "covid"
COVID_RAW = COVID / "raw"                        # <ceyrek>_raw.parquet (2013-2019)
COVID_LOANS = COVID / "loans"                    # <ceyrek>_loans.parquet (iki grup)
COVID_TMP = COVID / "tmp"                        # acilan CSV ve yarim dosyalar
COVID_MACRO = COVID / "macro_covid.parquet"
FULL = COVID / "full"                             # gizlenmemis toplu tablolar (git disi)
REPORTS = ROOT / "reports" / "covid"             # yayimlanan tablolar; yalniz covid_publish.py yazar

OBSERVATION_END = pd.Timestamp("2022-12-01")     # COVID deneyinde gozlem sonu (eski hat: 2020-02-01)
SNAPSHOT = pd.Timestamp("2020-02-01")            # portfoyun secildigi ay; 1. tahmin ayi = Mart 2020
MIN_LOANS = 30                                   # kucuk hucre kurali: kredi VE olay sayisi

GROUPS = {"2013-2019": range(2013, 2020), "2005-2012": range(2005, 2013)}


def quarters(group):
    return [f"{y}Q{q}" for y in GROUPS[group] for q in (1, 2, 3, 4)]


def raw_path(quarter):
    """Orneklenmis ham parquet: 2005-2012 mevcut hattan (salt okunur), 2013-2019 bu deneyden."""
    base = PROCESSED if int(quarter[:4]) <= 2012 else COVID_RAW
    return base / f"{quarter}_raw.parquet"


@contextmanager
def redirected(module, **values):
    """Modulun global sabitlerini gecici olarak degistirir; hata olsa da eski degerler geri gelir."""
    old = {k: getattr(module, k) for k in values}    # olmayan ad -> AttributeError
    try:
        for k, v in values.items():
            setattr(module, k, v)
        yield module
    finally:
        for k, v in old.items():
            setattr(module, k, v)
