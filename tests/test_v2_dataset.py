"""model-v2 egitim seti: COVID bilgisi egitime girmez, tarif model-v1 ile ayni. SENTETIK veri."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "covid" / "v2"))
import v2_paths as vp                   # noqa: E402
import build_v2_dataset as bv           # noqa: E402
import covid_paths as cp                # noqa: E402
import build_dataset                    # noqa: E402
import prepare_data                     # noqa: E402

CUT = pd.Timestamp("2020-02-01")


def raw_rows(loan, start, statuses, close=None, assistance=None, score="740"):
    """start'tan itibaren aylik kayitlar; close: son aydaki kapanis kodu; kesim sonrasi aylarda erteleme bayragi."""
    rows = []
    for i, s in enumerate(statuses):
        m = pd.Timestamp(start) + pd.DateOffset(months=i)
        rows.append({"loan_identifier": loan, "monthly_reporting_period": f"{m:%m%Y}", "loan_age": str(i),
                     "current_loan_delinquency_status": s, "origination_date": f"{pd.Timestamp(start) - pd.DateOffset(months=1):%m%Y}",
                     "zero_balance_code": close if i == len(statuses) - 1 else None,
                     **{c: (assistance if m > CUT else None) for c in vp.ASSISTANCE},
                     **dict.fromkeys(prepare_data.SAYISAL, "80"), "borrower_credit_score_at_origination": score,
                     "original_interest_rate": "4.5", "original_loan_to_value_ratio_ltv": "75", "number_of_borrowers": "2",
                     **dict.fromkeys(prepare_data.KATEGORIK, "R"), "property_state": "CA"})
    return rows


def macro():
    months = pd.date_range("2016-01-01", "2020-12-01", freq="MS")
    return pd.DataFrame({"ay": months, "property_state": "CA", "issizlik_eyalet": np.linspace(5, 4, len(months)),
                         "hpi_eyalet": np.linspace(100, 130, len(months)), "faiz_30y": 4.0, "issizlik_abd": 4.5})


# Ocak 2019'da baslar -> 14. ay Subat 2020
BEFORE = ["00"] * 14
LOANS = {
    "2016Q4": [("OPEN", BEFORE + ["00"] * 6, None), ("LATE_DEFAULT", BEFORE + ["01", "02", "03", "04"], None),
               ("LATE_PREPAY", BEFORE + ["00"], "01"), ("LATE_LOSS", BEFORE + ["02", "02"], "09")],
    "2017Q1": [("DEFAULT", ["00"] * 10 + ["01", "02", "03"] + ["04"] * 8, None), ("PREPAY", ["00"] * 8, "01"),
               ("AT_CUTOFF", ["00"] * 11 + ["01", "02", "03", "04"], None)],
}


@pytest.fixture
def build(tmp_path, con, monkeypatch):
    """Ham dosyalari yazar ve gercek betigin adimlarini calistirir."""
    monkeypatch.setattr(build_dataset, "ORNEK_YUZDE", 100)       # butun y=0 satirlari: her ay gorunsun
    macro().to_parquet(tmp_path / "macro.parquet", index=False)
    monkeypatch.setattr(build_dataset, "MAKRO", (tmp_path / "macro.parquet").as_posix())

    def run(name, change=lambda d: d):
        folder = tmp_path / name
        folder.mkdir()
        for q, loans in LOANS.items():
            d = pd.DataFrame([r for l, s, c in loans for r in raw_rows(l, "2019-01-01", s, c, "F")])
            change(d).astype("string").to_parquet(folder / f"{q}.parquet", index=False)
        out = folder / "training.parquet"
        bv.finalize(con, bv.sampled_rows(con, list(LOANS), folder / "raw", folder / "work", lambda q: folder / f"{q}.parquet"), out)
        return out
    return run


def test_no_month_or_event_after_cutoff(build, con):
    out = build("a")
    d = pd.read_parquet(out)
    assert pd.to_datetime(d["ay"]).max() == CUT
    events = d.groupby("kredi_id")["y"].max()
    assert (events[["OPEN", "LATE_DEFAULT", "LATE_PREPAY", "LATE_LOSS"]] == 0).all()     # kesim sonrasi olay -> sansurlu
    assert events["DEFAULT"] == 1 and events["PREPAY"] == 2
    assert events["AT_CUTOFF"] == 1                                                      # Subat 2020 dahil (v1 ile ayni)
    assert bv.verify(con, out)["last_month"] == "2020-02-01"


def test_assistance_fields_never_reach_training(build, tmp_path):
    out = build("a")
    raw = pd.concat(pd.read_parquet(p) for p in (tmp_path / "a" / "raw").glob("*.parquet"))
    for d in (pd.read_parquet(out), raw):
        assert not set(d.columns) & set(vp.ASSISTANCE)
    assert pd.to_datetime(raw["monthly_reporting_period"], format="%m%Y").max() == CUT
    assert not list((tmp_path / "a" / "raw").glob("*.tmp"))


def test_training_set_is_identical_whatever_happens_after_cutoff(build):
    """Kesimden sonraki HER seyi bozar (yas, gecikme, kapanis, skor): egitim seti birebir ayni kalmali."""
    def scramble(d):
        late = pd.to_datetime(d["monthly_reporting_period"], format="%m%Y") > CUT
        d.loc[late, ["loan_age", "current_loan_delinquency_status", "zero_balance_code"]] = ["99", "09", "03"]
        d.loc[late, ["borrower_credit_score_at_origination", "origination_date"]] = ["500", "012001"]
        return d
    a, b = pd.read_parquet(build("a")), pd.read_parquet(build("b", scramble))
    pd.testing.assert_frame_equal(a, b)
    pd.testing.assert_frame_equal(a, pd.read_parquet(build("c", lambda d: d[pd.to_datetime(
        d["monthly_reporting_period"], format="%m%Y") <= CUT])))


def test_split_and_order(build):
    d = pd.read_parquet(build("a"))
    assert set(d.loc[d["bolum"] == "egitim", "ceyrek"]) == {"2016Q4"} and set(d.loc[d["bolum"] == "dogrulama", "ceyrek"]) == {"2017Q1"}
    assert d.sort_values(["kredi_id", "ay"]).index.tolist() == list(range(len(d)))
    assert max(vp.TRAIN_YEARS) == 2016 and min(vp.TRAIN_YEARS) == 2005 and vp.VALID_YEAR == 2017 == max(vp.ALL_YEARS)


def test_verify_catches_leaks(build, con, tmp_path):
    d = pd.read_parquet(build("a"))
    for name, bad in {"month": d.assign(ay=pd.Timestamp("2020-03-01").date()), "column": d.assign(borrower_assistance_plan="F"),
                      "outcome": d.assign(zb_kod="01"), "cohort": d.assign(ceyrek="2018Q1"),
                      "duplicate": pd.concat([d, d]), "weight": d.assign(agirlik=1.5)}.items():
        p = tmp_path / f"{name}.parquet"
        bad.to_parquet(p, index=False)
        with pytest.raises(AssertionError):
            bv.verify(con, p)


def test_cutoff_and_sampling_equal_model_v1():
    assert vp.CUTOFF == prepare_data.KESIM == cp.SNAPSHOT
    assert (build_dataset.ORNEK_YUZDE, build_dataset.AGIRLIK) == (5, 20)
