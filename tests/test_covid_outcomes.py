"""src/covid/covid_outcomes.py: iki batma tanimi ve duyarliliklari, portfoy, birikimli egri. SENTETIK veri."""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "covid"))
import covid_outcomes as co             # noqa: E402
import covid_paths as cp                # noqa: E402

COLS = ["loan_identifier", "monthly_reporting_period", "current_loan_delinquency_status", "zero_balance_code",
        "borrower_assistance_plan", "alternative_delinquency_resolution"]


def loan(name, first, *months):
    """Ardisik aylar: her ay (gecikme, F?, C?, sifir bakiye kodu)."""
    out = []
    for i, m in enumerate(months):
        dq, f, c, zb = (list(m) + ["", "", ""])[:4] if isinstance(m, tuple) else (m, "", "", "")
        ay = pd.Timestamp(first) + pd.DateOffset(months=i)
        out.append((name, f"{ay:%m%Y}", f"{dq:02d}" if dq is not None else None, zb or None, f or "7", c or "7"))
    return out


@pytest.fixture
def events(tmp_path, con):
    def build(*loans):
        p = tmp_path / "x_raw.parquet"
        pd.DataFrame(sum(loans, []), columns=COLS, dtype="string").to_parquet(p, index=False)
        co.flags_table(con, [p.as_posix()])
        out = None
        for d in co.DEFINITIONS:
            e = co.events_for(con, d, tmp_path)
            out = e if out is None else out.merge(e, on="kredi_id")
        return out.set_index("kredi_id")
    return build


def when(e, name, definition):
    return int(e.loc[name, f"event_{definition}"]), f"{e.loc[name, f'month_{definition}']:%Y-%m}"


def test_plain_default_is_same_in_all_definitions(events):
    e = events(loan("A", "2020-03-01", 0, 1, 2, 3, 4))
    assert {when(e, "A", d) for d in co.DEFINITIONS} == {(1, "2020-06")}


def test_forbearance_then_deferral_is_not_adjusted_default(events):
    F = [(i, "F") for i in range(1, 5)]
    e = events(loan("A", "2020-03-01", 0, *F, (0, "", "C"), (0, "", "C")))
    assert when(e, "A", "raw") == (1, "2020-06")
    assert all(e.loc["A", f"event_{d}"] == 0 for d in ("adjusted", "grace3", "c_onset", "ever_assisted"))


def test_still_delinquent_after_forbearance(events):
    e = events(loan("A", "2020-03-01", 0, 1, (2, "F"), (3, "F"), 4, 5, 6, 7))      # F Haziran'da biter
    assert when(e, "A", "raw") == (1, "2020-06")
    assert when(e, "A", "adjusted") == (1, "2020-07")
    assert when(e, "A", "grace3") == (1, "2020-10")
    assert e.loc["A", "event_ever_assisted"] == 0


def test_sticky_deferral_flag_hides_redefault_only_in_adjusted(events):
    e = events(loan("A", "2020-07-01", (0, "", "C"), (1, "", "C"), (2, "", "C"), (3, "", "C")))
    assert e.loc["A", "event_adjusted"] == 0
    assert when(e, "A", "c_onset") == (1, "2020-10")


def test_loss_closure_counts_in_every_definition(events):
    e = events(loan("A", "2020-03-01", 0, (1, "F"), (2, "F"), (3, "F"), (None, "", "", "09")))
    assert when(e, "A", "raw") == (1, "2020-06")
    assert when(e, "A", "ever_assisted") == (1, "2020-07")


def test_exemption_starts_after_snapshot(events):
    e = events(loan("A", "2019-11-01", (2, "F"), (3, "F"), 0, 0, 0))
    assert when(e, "A", "adjusted") == (1, "2019-12")          # Subat 2020 portfoyu tanima gore degismez


def frame(rows):
    d = pd.DataFrame(rows, columns=["kredi_id", "event_raw", "month_raw"])
    return d.assign(month_raw=pd.to_datetime(d["month_raw"]))


def test_portfolio_excludes_past_events_and_future_loans():
    e = frame([("past", 1, "2020-02-01"), ("ok", 1, "2020-03-01"), ("future", 0, "2022-12-01")])
    s = pd.DataFrame({"kredi_id": e["kredi_id"], "first_month": pd.to_datetime(["2015-01-01", "2015-01-01", "2020-03-01"])})
    assert co.portfolio(e, s, cp.SNAPSHOT)["kredi_id"].tolist() == ["ok"]


def test_realized_curve_by_hand():
    d = frame([("a", 1, "2020-03-01"), ("b", 2, "2020-04-01"), ("c", 1, "2020-04-01"), ("d", 0, "2022-12-01")])
    c = co.realized_curve(d, "raw", cp.SNAPSHOT, horizon=2)
    assert c["at_risk"].tolist() == [4, 3]
    assert c["batma"].tolist() == pytest.approx([0.25, 0.25 + 0.75 / 3])
    assert c["erken"].tolist() == pytest.approx([0, 0.25])


def test_default_status_rows_sum_to_defaults():
    d = frame([(str(i), 1, "2020-06-01") for i in range(4)] + [("x", 0, "2022-12-01")])
    d = d.assign(f=[True, False, False, False, False], c=[True, True, False, False, False],
                 assisted=[True, True, False, False, False])
    r = co.default_status(d, cp.SNAPSHOT, 12)
    assert (r["F_or_C"], r["neither"], r["raw_defaults"]) == (2, 2, 4)
    assert r["raw_default_pct"] == 80 and r["F_or_C_pct"] == 50 and r["raw_default_pct_from_F_or_C"] == 40


def test_outcome_after_90(tmp_path, con):
    p = tmp_path / "y_raw.parquet"
    rows = (loan("cured", "2018-01-01", 3, 2, (0, "", "C")) + loan("still", "2018-01-01", 3, 4, 5)
            + loan("lost", "2018-01-01", 3, (None, "", "", "09")) + loan("paid", "2018-01-01", 3, 0, (None, "", "", "01")))
    pd.DataFrame(rows, columns=COLS, dtype="string").to_parquet(p, index=False)
    t = co.outcome_after_90(con, [p.as_posix()], "2018-01-01", "2018-01-01", 2)
    assert t["n"].to_dict() == {"current": 1, "dq_90_plus": 1, "loss_closure": 1, "prepaid": 1}
    assert t.loc["current", "with_c"] == 1
