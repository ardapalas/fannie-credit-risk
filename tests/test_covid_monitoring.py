"""src/covid/covid_monitoring.py: PSI, dilimler, esik gecisleri, alarm. SENTETIK veri."""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "covid"))
import covid_monitoring as cm           # noqa: E402


def test_psi_by_hand():
    # paylar 0,5/0,5 -> 0,8/0,2: 0,3 ln 1,6 - 0,3 ln 0,4
    assert cm.psi([50, 50], [80, 20]) == pytest.approx(0.3 * math.log(1.6) - 0.3 * math.log(0.4))


def test_psi_identical_distribution_is_zero_and_size_free():
    assert cm.psi([10, 20, 70], [1, 2, 7]) == pytest.approx(0)


def test_psi_empty_bin_is_finite():
    v = cm.psi([50, 50, 0], [50, 40, 10])
    assert math.isfinite(v) and v > 0.25


def test_numeric_bins_are_deciles_and_count_everything():
    ref = pd.Series(np.arange(1000.0))
    rule = cm.learn_bins(ref, False)
    c = cm.bin_counts(ref, rule)
    assert c.sum() == 1000 and (c[:10] == 100).all()
    c = cm.bin_counts(pd.Series([-5.0, 5000.0, None]), rule)
    assert c[0] == 1 and c[9] == 1 and c[-1] == 1 and c.sum() == 3


def test_unseen_category_and_missing_have_own_bins():
    rule = cm.learn_bins(pd.Series(["R", "C", "R"]), True)
    assert cm.bin_counts(pd.Series(["C", "R", "Z", None]), rule).tolist() == [1, 1, 1, 1]


def test_monthly_psi_flags_only_the_shifted_month():
    shift = pd.Timestamp("2020-06-01")

    def tables(m):
        x = np.arange(1000.0)
        return pd.DataFrame({"moves": x + (500 if m == shift else 0), "stays": x})

    p = cm.monthly_psi(tables, cm.REFERENCE).set_index(["variable", "month"])["psi"]
    assert p[("moves", shift)] > 0.25
    assert p["moves"].drop(shift).abs().max() < 1e-9 and p["stays"].abs().max() < 1e-9


def test_crossings_report_first_month_after_start():
    s = pd.Series(0.01, index=cm.MONTHS)
    s["2019-05"], s["2020-04"], s["2020-07"] = 0.3, 0.15, 0.4
    c = cm.crossings(pd.DataFrame({"month": s.index, "variable": "x", "psi": s.to_numpy()})).iloc[0]
    assert (c["first_ge_0.10"], c["first_ge_0.25"], c["max_month"]) == ("2020-04", "2020-07", "2020-07")
    assert c["max_2019"] == 0.3


def test_alarm_uses_2019_ratio():
    m = pd.date_range("2019-01-01", "2020-02-01", freq="MS")
    d = pd.DataFrame({"month": m, "predicted_raw": 100.0, "actual_raw": 50, "predicted_adjusted": 100.0, "actual_adjusted": 50})
    d.loc[13, "actual_raw"] = 75
    a = cm.add_alarm(d)
    assert a["expected_raw"].tolist() == pytest.approx([50] * 14)
    assert a["alarm_high_raw"].tolist() == [False] * 13 + [True]
    assert not a["alarm_high_adjusted"].any() and not a["alarm_low_raw"].any()
    d.loc[13, "actual_raw"] = 25                                  # model fazla tahmin ediyor
    assert cm.add_alarm(d)["alarm_low_raw"].tolist() == [False] * 13 + [True]
