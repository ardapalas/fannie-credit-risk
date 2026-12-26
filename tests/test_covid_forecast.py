"""src/covid/covid_forecast.py: makro sarmalayici mevcut kodla ayni sonucu verir. SENTETIK veri, SAHTE model."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "covid"))
import covid_forecast as cf             # noqa: E402
import build_dataset                    # noqa: E402
from features import KATEGORIK, OZELLIKLER  # noqa: E402
from stres import makro_ozellikleri, senaryo_calistir  # noqa: E402

MONTHS = pd.date_range("2019-01-01", "2020-12-01", freq="MS")


class FakeModel:
    """Olasiliklar yas, issizlik ve guncel LTV'ye bagli."""
    def predict_proba(self, x):
        p1 = 0.001 + 0.0001 * x["yas"] + 0.001 * x["issizlik_eyalet"] + 0.0001 * x["guncel_ltv"]
        p2 = 0.01 + 0.002 * x["faiz_farki"].clip(lower=0)
        return np.column_stack([1 - p1 - p2, p1, p2]).astype(float)


M = {"model": FakeModel(), "kategoriler": {c: ["CA", "TX", "x"] for c in KATEGORIK},
     "kalibrasyon": {1: (1.1, 0.2), 2: (0.9, -0.1)}}


def macro(constant=False):
    parts = []
    for k, st in enumerate(("CA", "TX")):
        i = np.zeros(len(MONTHS)) if constant else np.arange(len(MONTHS))
        parts.append(pd.DataFrame({"ay": MONTHS, "property_state": st, "issizlik_eyalet": 4 + k + 0.3 * i,
                                   "hpi_eyalet": 100 + 2.0 * i, "faiz_30y": 4 - 0.05 * i, "issizlik_abd": 5 + 0.1 * i}))
    return pd.concat(parts, ignore_index=True)


@pytest.fixture
def loans():
    d = pd.DataFrame({c: ["x"] * 3 if c in KATEGORIK else [1.0, 2.0, 3.0] for c in OZELLIKLER})
    d["property_state"] = ["CA", "TX", "PR"]                 # PR: eyalet makrosu yok
    d["original_interest_rate"], d["original_loan_to_value_ratio_ltv"] = 4.5, 80.0
    d["kredi_id"] = ["a", "b", "c"]
    d["start_month"] = pd.to_datetime(["2019-01-01", "2019-03-01", "2019-02-01"])
    return d


def test_wrapper_matches_makro_ozellikleri(loans):
    t = pd.Timestamp("2020-04-01")
    x = cf.month_features(loans, macro(), t)
    assert list(x.columns) == OZELLIKLER
    ref = makro_ozellikleri(loans, macro(), loans["start_month"], t)
    pd.testing.assert_frame_equal(x[ref.columns], ref)
    assert x["guncel_ltv"].tolist() == pytest.approx([80 * 100 / 130, 80 * 104 / 130, 80])


def test_wrapper_matches_build_dataset_sql(loans, veri_dizini, con):
    """Ayni makro dosyasi: build_dataset'in SQL'i ile sarmalayici ayni ozellikleri verir."""
    t = pd.Timestamp("2020-04-01")
    macro().to_parquet(veri_dizini / "makro.parquet", index=False)
    k = loans.drop(columns=["start_month", "yas", "issizlik_eyalet", "faiz_farki", "guncel_ltv", "issizlik_degisim"])
    k.assign(ceyrek="2012Q1", ilk_90_ay=None, son_ay=t, zb_kod=None, batma_ay=None, olay="batti", olay_ay=t
             ).to_parquet(veri_dizini / "tum_krediler.parquet", index=False)
    age = [15, 13, 14]
    pd.DataFrame({"kredi_id": loans["kredi_id"], "ay": [t.date()] * 3, "yas": age, "y": 1}
                 ).to_parquet(veri_dizini / "kredi_ay.parquet", index=False)
    build_dataset.egitim_seti_olustur(con)
    ref = pd.read_parquet(veri_dizini / "egitim_seti.parquet").sort_values("kredi_id", ignore_index=True)
    x = cf.month_features(loans, macro(), t)
    for c in ("yas", "issizlik_eyalet", "faiz_farki", "guncel_ltv", "issizlik_degisim"):
        assert x[c].astype(float).tolist() == pytest.approx(ref[c].astype(float).tolist()), c


def test_constant_macro_path_equals_senaryo_calistir(loans):
    snap, mk = pd.Timestamp("2019-12-01"), macro(constant=True)
    path = []
    for t in range(1, 13):
        q = cf.score(cf.month_features(loans, mk, snap + pd.DateOffset(months=t)), M)
        path.append((q[:, 1], q[:, 2]))
    steps = [(a.mean(), b.mean(), s.mean()) for a, b, s in cf.chain(path)]
    e = cf.fixed_macro_curve(loans, mk, M, snap, horizon=12)
    assert np.allclose(np.array(steps), e[["batma", "erken", "acik"]].to_numpy(), atol=1e-14)


def test_needed_covers_risk_set_and_portfolios():
    ts = pd.Timestamp
    d = pd.DataFrame({"first_month": [ts("2015-01-01"), ts("2015-01-01"), ts("2019-06-01")],
                      "in_covid": [True, False, False], "in_precovid": [False, False, False]})
    for k in cf.co.DEFINITIONS:
        d[f"month_{k}"] = [ts("2020-03-01"), ts("2020-01-01"), ts("2020-01-01")]
    assert cf.needed(d, ts("2019-01-01")).tolist() == [True, True, False]
    assert cf.needed(d, ts("2021-01-01")).tolist() == [True, False, False]      # kapandi ama zincirde
    assert cf.needed(d, ts("2022-03-01")).tolist() == [False, False, False]
