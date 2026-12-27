"""model-v2 karsilastirmasi: Platt tersi, eslesmis bootstrap ve onceden belirlenen yargi kurallari. SENTETIK veri."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "covid" / "v2"))
import compare_v2 as cv                 # noqa: E402
import covid_report as cr               # noqa: E402

SNAPSHOT = pd.Timestamp("2020-02-01")
K1, K2 = {1: (1.09, 0.31), 2: (1.05, -0.05)}, {1: (1.07, 0.64), 2: (1.03, 0.11)}


def test_platt_is_inverted_exactly():
    p = np.random.default_rng(0).uniform(1e-5, 0.2, (4, 50, 2))
    q = cv.recalibrate(p, K1)
    assert np.allclose(cv.uncalibrate(q, K1), p, atol=1e-12)
    assert not np.allclose(cv.recalibrate(p, K2), q)


def test_weighted_auc_matches_sklearn_with_ties():
    rng = np.random.default_rng(1)
    s, y, w = rng.integers(0, 20, 400) / 20, rng.uniform(size=400) < 0.2, rng.integers(0, 4, 400).astype(float)
    n1, (a,) = cv.MonthRanks(np.arange(400), y, [s]).auc(w)
    assert a == pytest.approx(roc_auc_score(y, s, sample_weight=w)) and n1 == w[y].sum()


@pytest.fixture
def sample():
    """2.000 kredi, 24 ay; v2 skoru gercek riski bilir, v1 gurultulu."""
    rng, n = np.random.default_rng(2), 2000
    risk = rng.uniform(size=n)
    month = np.where(rng.uniform(size=n) < 0.5 * risk, rng.integers(1, 25, n), 99)
    d = pd.DataFrame({"kredi_id": [f"L{i}" for i in range(n)], "in_covid": True, "ceyrek": np.where(np.arange(n) % 2, "2018Q1", "2015Q1"),
                      "property_state": np.where(np.arange(n) % 10 == 1, "PR", "CA")})
    for k in cv.PRIMARY_DEFINITIONS:
        d[f"month_{k}"] = [SNAPSHOT + pd.DateOffset(months=int(min(m, 24))) for m in month]
        d[f"event_{k}"] = np.where(month < 99, 1, 0)
    good = np.repeat(np.stack([risk, risk], 1)[None], 24, 0) / 10
    return d, good, np.clip(good + rng.normal(0, 0.05, good.shape), 1e-6, 0.3)


def test_bootstrap_point_estimate_equals_stage1_metric_and_is_repeatable(sample, monkeypatch):
    d, good, noisy = sample
    mask = np.ones(len(d), bool)
    a = cv.bootstrap(d, mask, noisy, good, SNAPSHOT, replicates=40)
    pd.testing.assert_frame_equal(a, cv.bootstrap(d, mask, noisy, good, SNAPSHOT, replicates=40))
    assert (a["low"] > 0).all() and (a["low"] <= a["difference"]).all() and (a["difference"] <= a["high"]).all()
    monkeypatch.setattr(cr.co, "DEFINITIONS", dict.fromkeys(cv.PRIMARY_DEFINITIONS)) if isinstance(cr.co.DEFINITIONS, dict) else \
        monkeypatch.setattr(cr.co, "DEFINITIONS", cv.PRIMARY_DEFINITIONS)
    r = cv.ranking_rows(d, {"x": mask}, good, "covid", SNAPSHOT, {"model": "v2"})
    r = r[(r["horizon"] == 24) & (r["event"] == "default")].set_index("definition")
    assert a.set_index("definition")["auc_v2"].to_dict() == pytest.approx(r["auc_within_month"].to_dict())


def test_cohort_masks(sample):
    d = sample[0]
    m = cv.cohort_masks(d)
    assert (m["2013-2016"] | m["2017"] | m["2018-2019"]).all() and m["2013-2019"].all()
    assert m[cv.NO_PR].sum() == (d["ceyrek"].eq("2018Q1") & d["property_state"].ne("PR")).sum() < m["2018-2019"].sum()


def boot(raw, adjusted):
    return pd.DataFrame([{"definition": k, "difference": np.mean(v), "low": v[0], "high": v[1]}
                         for k, v in (("raw", raw), ("adjusted", adjusted))])


SPREAD = {"raw": [0.800, 0.802, 0.801], "adjusted": [0.75, 0.751, 0.752]}


@pytest.mark.parametrize("raw, adjusted, expected", [
    ((0.01, 0.03), (0.01, 0.02), "v2 daha iyi"), ((-0.03, -0.01), (-0.02, -0.01), "v1 daha iyi"),
    ((0.01, 0.03), (-0.01, 0.03), "sonuc yok ya da tanima bagli"), ((0.01, 0.03), (-0.03, -0.01), "sonuc yok ya da tanima bagli"),
    ((0.0005, 0.0015), (0.01, 0.02), "ayirt edilemez")])
def test_ranking_verdict(raw, adjusted, expected):
    assert cv.ranking_verdict(boot(raw, adjusted), SPREAD) == expected


def test_level_verdict():
    base = dict.fromkeys(("raw", "adjusted", "grace3", "c_onset", "ever_assisted"), 0.5)
    assert cv.level_verdict(base, {k: 0.3 for k in base}) == "v2 daha iyi"
    assert cv.level_verdict(base, {k: 0.9 for k in base}) == "v1 daha iyi"
    assert cv.level_verdict(base, {k: 0.52 for k in base}) == "esit"
    assert cv.level_verdict(base, {**{k: 0.3 for k in base}, "raw": 0.9}) == "tanima bagli"
    assert cv.level_verdict(base, {**{k: 0.3 for k in base}, "raw": 0.48}) == "tanima bagli"
