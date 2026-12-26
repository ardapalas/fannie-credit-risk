"""src/covid veri hazirlama ve makro: SENTETIK zip ve satirlar; gercek data/ klasorune dokunulmaz."""
import sys
import zipfile
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "covid"))
import covid_data_summary as ds         # noqa: E402
import covid_paths as cp                # noqa: E402
import fetch_covid_macro as fm          # noqa: E402
import prepare_covid_data as pc         # noqa: E402
import prepare_data                     # noqa: E402

FIELDS = (["loan_identifier", "monthly_reporting_period", "current_loan_delinquency_status", "zero_balance_code",
           "borrower_assistance_plan", "alternative_delinquency_resolution"]
          + prepare_data.SAYISAL + prepare_data.KATEGORIK)


@pytest.fixture
def covid_dirs(tmp_path, monkeypatch):
    for name in ("RAW_ZIPS", "PROCESSED", "COVID_RAW", "COVID_LOANS", "COVID_TMP"):
        (tmp_path / name).mkdir()
        monkeypatch.setattr(cp, name, tmp_path / name)
    monkeypatch.setattr(pc, "DISK_MARGIN", 0)
    monkeypatch.setattr(prepare_data, "alan_adlari", lambda *a: FIELDS)
    return tmp_path


def write_zip(quarter, loans, reverse=False):
    """Kredi basina iki ay: 01/2020 ve 05/2020 (ikincisi 90+ ve ertelemede)."""
    tail = ["3.5", "200000", "360", "75", "75", "2", "30", "740", "720", "", "R", "N", "P", "SF", "P", "CA", ""]
    rows = ["|".join([i, m, g, "", f, "7"] + tail)
            for i in loans for m, g, f in (("012020", "00", ""), ("052020", "03", "F"))]
    with zipfile.ZipFile(cp.RAW_ZIPS / f"{quarter}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{quarter}.csv", "\n".join(rows[::-1] if reverse else rows) + "\n")


def test_sample_is_repeatable_and_order_independent(covid_dirs, con):
    ids = [f"L{i:05d}" for i in range(2000)]
    write_zip("2013Q1", ids)
    write_zip("2013Q2", ids, reverse=True)
    pc.prepare_quarter(con, "2013Q1")
    pc.prepare_quarter(con, "2013Q2")
    a, b = (pd.read_parquet(cp.COVID_LOANS / f"{q}_loans.parquet") for q in ("2013Q1", "2013Q2"))
    assert 60 < len(a) < 140                                       # ~%5
    assert a["kredi_id"].tolist() == b["kredi_id"].tolist()
    expected = con.sql("SELECT i FROM (SELECT unnest($1) AS i) WHERE hash(i) % 1000 < 50", params=[ids]).df()["i"]
    assert set(a["kredi_id"]) == set(expected)                     # prepare_data ile ayni hash kurali


def test_window_extends_past_2020_and_keeps_assistance_fields(covid_dirs, con):
    write_zip("2014Q1", [f"L{i:05d}" for i in range(500)])
    pc.prepare_quarter(con, "2014Q1")
    d = pd.read_parquet(cp.COVID_LOANS / "2014Q1_loans.parquet")
    assert (d["olay"] == "batti").all() and (d["batma_ay"] == pd.Timestamp("2020-05-01")).all()
    raw = pd.read_parquet(cp.raw_path("2014Q1"))
    assert set(raw["borrower_assistance_plan"].dropna()) == {"F"}
    assert prepare_data.KESIM == pd.Timestamp("2020-02-01")        # eski hattin kesimi geri geldi


def test_resume_skips_done_and_recovers_from_failure(covid_dirs, con, monkeypatch):
    write_zip("2015Q1", [f"L{i:05d}" for i in range(500)])
    with monkeypatch.context() as m:
        def boom(*a):
            (cp.COVID_TMP / "2015Q1_raw.parquet").write_bytes(b"yarim")
            raise RuntimeError("kesildi")
        m.setattr(prepare_data, "ham_parquet", boom)
        with pytest.raises(RuntimeError, match="kesildi"):
            pc.prepare_quarter(con, "2015Q1")
    assert not cp.raw_path("2015Q1").exists()
    assert not (cp.COVID_TMP / "2015Q1.csv").exists()              # acilan CSV her durumda silinir
    assert pc.prepare_quarter(con, "2015Q1") is True
    assert pc.prepare_quarter(con, "2015Q1") is False              # ikinci kez islenmez
    assert (cp.RAW_ZIPS / "2015Q1.zip").exists()                   # zip silinmez
    assert not list(cp.COVID_TMP.iterdir())


def test_raw_path_uses_existing_files_for_old_cohorts(covid_dirs):
    assert cp.raw_path("2012Q4").parent == cp.PROCESSED
    assert cp.raw_path("2013Q1").parent == cp.COVID_RAW


def test_redirected_restores_on_error():
    old = prepare_data.HAM
    with pytest.raises(ValueError):
        with cp.redirected(prepare_data, HAM="x"):
            assert prepare_data.HAM == "x"
            raise ValueError
    assert prepare_data.HAM == old


def macro(values, months=("2020-01-01", "2020-02-01")):
    return pd.DataFrame({"ay": pd.to_datetime(list(months)), "property_state": "CA", "issizlik_eyalet": values,
                         "hpi_eyalet": [100.0, 110.0], "faiz_30y": 3.5, "issizlik_abd": 4.0})


def test_macro_compare_reports_revision():
    t = fm.compare(macro([4.0, 5.0]), macro([4.0, 5.5])).set_index("series")
    assert t.loc["issizlik_eyalet", "max_abs_diff"] == pytest.approx(0.5)
    assert t.loc["issizlik_eyalet", "max_month"] == "2020-02"
    assert t.loc["issizlik_eyalet", "changed_pct"] == pytest.approx(50)
    assert t.loc["hpi_eyalet", "max_abs_diff"] == 0


def test_macro_trim_cuts_and_rejects_gaps():
    assert len(fm.trim(macro([4.0, 5.0], ("2022-12-01", "2023-01-01")))) == 1
    with pytest.raises(ValueError, match="issizlik_eyalet"):
        fm.trim(macro([4.0, None]))


def test_small_cells_are_hidden():
    d = ds.hide_small(pd.DataFrame({"loans": [29, 30], "x_pct": [1.0, 2.0]}), "loans", ["x_pct"])
    assert d.loc[0].isna().all() and d.loc[1].tolist() == [30, 2.0]


def test_assistance_fill_counts_open_loans(covid_dirs, con):
    write_zip("2014Q1", [f"L{i:05d}" for i in range(2000)])
    pc.prepare_quarter(con, "2014Q1")
    raw = pd.read_parquet(cp.raw_path("2014Q1")).assign(loan_holdback_indicator=None)
    raw["loan_holdback_indicator"] = raw["loan_holdback_indicator"].astype("string")
    raw.to_parquet(cp.raw_path("2014Q1"), index=False)
    f = ds.assistance_fill(con, [cp.raw_path("2014Q1").as_posix()], "g").set_index("month")
    assert f["cohort"].unique().tolist() == ["2014"]
    assert f.loc["2020-01-01", "forbearance_pct"] == 0 and f.loc["2020-05-01", "forbearance_pct"] == 100
    assert f.loc["2020-05-01", "dq90_pct"] == 100 and (f["field83_filled"] == 0).all()
