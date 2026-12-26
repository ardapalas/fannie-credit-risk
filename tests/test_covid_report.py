"""src/covid/covid_report.py: seviye, siralama, kirilim ve makro kanallari. SENTETIK veri, SAHTE model."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "covid"))
import covid_outcomes as co             # noqa: E402
import covid_paths as cp                # noqa: E402
import covid_report as cr               # noqa: E402

SNAP = cp.SNAPSHOT


def loans(n=60):
    d = pd.DataFrame({"kredi_id": [f"L{i:03d}" for i in range(n)], "in_covid": True, "cohort": ["2013"] * (n - 10) + ["2014"] * 10})
    for k in co.DEFINITIONS:
        d[f"event_{k}"], d[f"month_{k}"] = 0, pd.Timestamp("2022-12-01")
    d.loc[:4, ["event_raw", "month_raw"]] = [1, pd.Timestamp("2020-06-01")]
    return d


@pytest.fixture
def scores(monkeypatch):
    """Batan ilk 5 krediye en yuksek skor -> AUC 1."""
    def read(group, month):
        d = loans()
        return pd.DataFrame({"q_default": np.where(d.index < 5, 0.02, 0.01), "q_prepay": 0.1}, index=d["kredi_id"])
    monkeypatch.setattr(cr, "read_scores", read)


def test_predicted_chain_matches_closed_form(scores):
    d = loans()
    curve, loan = cr.predicted_chain("g", d["kredi_id"], SNAP)
    q, s = 0.01, 1 - 0.11
    assert loan.loc[10, "pred_default_12"] == pytest.approx(q * (1 - s ** 12) / (1 - s))
    assert curve["month"].tolist() == list(range(1, 25))
    total = curve.iloc[-1][["batma", "erken", "acik"]].sum()
    assert total == pytest.approx(1)


def test_ranking_perfect_score(scores):
    r = cr.ranking("g", loans(), "covid", SNAP).set_index(["definition", "horizon", "event"])
    assert r.loc[("raw", 12, "default"), "events"] == 5
    assert r.loc[("raw", 12, "default"), "auc_within_month"] == 1
    assert r.loc[("raw", 12, "default"), "loan_months"] == 60 * 12 - 5 * 8     # olaydan sonra riskte degil


def test_pool_small_cannot_be_recovered_by_subtraction():
    k = pd.Series(["GU"] * 25 + ["VI"] * 37 + ["CA"] * 100)
    assert cr.pool_small(k).value_counts().to_dict() == {"CA": 100, "GU+VI": 62}      # 25 tek basina kalmaz
    k = pd.Series(["GU"] * 20 + ["VI"] * 17 + ["CA"] * 100)
    assert cr.pool_small(k).value_counts().to_dict() == {"CA": 100, "GU+VI": 37}
    assert cr.pool_small(pd.Series(["CA"] * 30)).eq("CA").all()


def test_breakdown_pools_small_cells(scores):
    d = loans()
    _, loan = cr.predicted_chain("g", d["kredi_id"], SNAP)
    t = cr.breakdown(d, loan, "cohort", SNAP).set_index("cohort")
    assert t.index.tolist() == ["2013+2014"] and t.loc["2013+2014", "loans"] == 60
    assert t["raw_default_pct"].iloc[0] == pytest.approx(100 * 5 / 60)


def test_level_ratio():
    k = {"group": "g", "portfolio": "covid"}
    real = pd.DataFrame([{**k, "definition": "raw", "month": h, "at_risk": 100, "batma": 0.04, "erken": 0.2} for h in (1, 12, 24)])
    p = pd.DataFrame([{**k, "month": h, "batma": 0.02, "erken": 0.3} for h in (12, 24)])
    t = cr.level_table(real, p, p.assign(batma=0.01)).set_index(["event", "horizon"])
    assert t.loc[("default", 12), "ratio_real_macro"] == pytest.approx(0.5)
    assert t.loc[("default", 24), "ratio_fixed_macro"] == pytest.approx(0.25)
    assert t.loc[("prepay", 12), "ratio_real_macro"] == pytest.approx(1.5)
