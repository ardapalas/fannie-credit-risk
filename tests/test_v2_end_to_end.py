"""model-v2 hatti uctan uca, SENTETIK: egitim -> dondurma -> tahmin -> karsilastirma -> yayim -> sekiller."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "covid" / "v2"))
import v2_paths as vp                   # noqa: E402
import compare_v2 as cv                 # noqa: E402
import covid_forecast as cf             # noqa: E402
import covid_outcomes as co             # noqa: E402
import covid_paths as cp                # noqa: E402
import prespecified as ps               # noqa: E402
import publish_v2 as pv                 # noqa: E402
import score_v2 as sv                   # noqa: E402
import train_v2 as tv                   # noqa: E402
from test_v2_train import SMALL, rows   # noqa: E402

N = 3000


def covid_loans():
    rng = np.random.default_rng(5)
    d = rows(N, seed=5).drop(columns=["y", "agirlik", "bolum", "ay"])
    d["kredi_id"] = [f"C{i:05d}" for i in range(N)]
    d["ceyrek"] = np.resize(["2014Q1", "2017Q1", "2018Q1", "2019Q1"], N)
    d["property_state"] = np.where(rng.uniform(size=N) < 0.02, "PR", rng.choice(["CA", "TX"], N))
    d["start_month"] = d["first_month"] = pd.Timestamp("2018-01-01")
    d["in_covid"], d["in_precovid"] = True, False
    event, month = rng.choice([0, 1, 2], N, p=[0.4, 0.3, 0.3]), rng.integers(1, 25, N)
    for k in co.DEFINITIONS:
        d[f"event_{k}"] = event
        d[f"month_{k}"] = [cp.SNAPSHOT + pd.DateOffset(months=int(m) if e else 34) for e, m in zip(event, month)]
    return d


def macro():
    m = pd.date_range("2018-01-01", "2022-12-01", freq="MS")
    return pd.concat([pd.DataFrame({"ay": m, "property_state": s, "issizlik_eyalet": np.linspace(4, 8, len(m)), "faiz_30y": 3.5,
                                    "hpi_eyalet": np.linspace(100, 140, len(m)), "issizlik_abd": 5.0}) for s in ("CA", "TX")], ignore_index=True)


@pytest.fixture
def project(tmp_path, monkeypatch):
    rows().to_parquet(tmp_path / "training.parquet", index=False)
    macro().to_parquet(tmp_path / "macro.parquet", index=False)
    for name, value in {"TRAINING_SET": tmp_path / "training.parquet", "MODELS": tmp_path / "models", "DATA": tmp_path / "data",
                        "REPORTS": tmp_path / "reports", "SEEDS": (42, 43)}.items():
        monkeypatch.setattr(vp, name, value)
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "README.md").write_text(f"{ps.START}\nkural\n{ps.END}\n", encoding="utf-8")
    monkeypatch.setattr(cp, "COVID_MACRO", tmp_path / "macro.parquet")
    monkeypatch.setattr(cf, "load_loans", lambda group: covid_loans())
    monkeypatch.setattr(cf, "FIRST_SCORED", pd.Timestamp("2020-02-01"))      # az ay: test hizli
    monkeypatch.setattr(cf, "fixed_macro", lambda *a: None)
    monkeypatch.setattr(cp, "OBSERVATION_END", pd.Timestamp("2022-03-01"))
    monkeypatch.setattr(cp, "GROUPS", {sv.MAIN_GROUP: cp.GROUPS[sv.MAIN_GROUP]})
    small_fit = tv.fit
    monkeypatch.setattr(tv, "fit", lambda train, seed: small_fit(train, seed, SMALL))
    return tmp_path


def test_pipeline(project, monkeypatch):
    tv.main()
    with pytest.raises(AssertionError, match="once"):
        sv.main()                                                # dondurulmadan tahmin yok
    ps.main()
    sv.main()
    window = {f"{sv.MAIN_GROUP}_{m:%Y-%m}.parquet" for m in cv.cr.window(cp.SNAPSHOT)}
    assert {p.name for p in sv.scores_dir(43).iterdir()} == window < {p.name for p in sv.scores_dir(42).iterdir()}

    monkeypatch.setattr(cf, "SCORES", sv.scores_dir(43))         # "v1" rolunde baska bir model
    monkeypatch.setattr(cv, "model_yukle", lambda: cv.load_model(43))
    monkeypatch.setattr(cv, "SEED_MODELS", ["v2_seed42", "v2_seed43"])
    done = [cv.evaluate(m, sv.MAIN_GROUP, "covid") for m in ("v1", "v2_seed42", "v2_seed43")]
    level, ranking = pd.DataFrame([r for x in done for r in x[0]]), pd.concat([x[2] for x in done], ignore_index=True)
    a = level[(level["cohorts"] == "2013-2019") & (level["calibration"] == "own")].set_index(["model", "definition", "horizon", "event"])["predicted_pct"]
    assert a["v1"].to_dict() == pytest.approx(a["v2_seed43"].to_dict())              # ayni skor -> ayni sonuc

    # Seviye, kredi kredi elle zincirle ayni
    d = covid_loans()
    q = cv.load_scores("v2_seed42", sv.MAIN_GROUP, d["kredi_id"], cv.cr.window(cp.SNAPSHOT))
    alive = np.cumprod(np.concatenate([np.ones((1, N)), 1 - q.sum(-1)[:-1]]), axis=0)
    assert a["v2_seed42", "raw", 24, "default"] == pytest.approx(100 * (alive * q[..., 0]).sum(0).mean())

    masks = cv.cohort_masks(d)
    q1 = cv.load_scores("v1", sv.MAIN_GROUP, d["kredi_id"], cv.cr.window(cp.SNAPSHOT))
    boots = pd.concat([cv.bootstrap(d, masks[k], q1, q, cp.SNAPSHOT, 10).assign(cohorts=k) for k in (cv.PRIMARY, cv.NO_PR)])
    v = cv.verdicts(level, ranking, boots)
    assert v["cohorts"].tolist() == [cv.PRIMARY, cv.NO_PR] and v[["ranking", "level"]].notna().all().all()

    out = {"level": pv.publish_level(level), "ranking": pv.publish_ranking(ranking)}
    check_published(out, level)
    for k, t in out.items():
        t.to_csv(vp.REPORTS / f"{k}.csv", index=False)
    monkeypatch.setattr(pv, "SEED_MODELS", ["v2_seed42", "v2_seed43"])
    with cp.redirected(cp, REPORTS=vp.REPORTS):
        pv.fig_level(pd.read_csv(vp.REPORTS / "level.csv"))
        pv.fig_ranking(pd.read_csv(vp.REPORTS / "ranking.csv"))
    assert (vp.REPORTS / "level_ratio.png").exists() and (vp.REPORTS / "ranking_auc.png").exists()


def check_published(out, full):
    level, ranking = out["level"], out["ranking"]
    x = level[level["cohorts"] == cv.NO_PR]
    assert set(x["horizon"]) == {24} and set(x["event"]) == {"default"} and x[["events", "realized_pct"]].isna().all().all()
    raw = x["definition"] == "raw"
    assert (x.loc[raw, "ratio"] == x.loc[raw, "ratio"].round(2)).all()
    assert x.loc[~raw, ["ratio", "distance"]].isna().all().all()  # PR'deki birkac batma cikarmayla bulunamaz
    assert ranking.loc[ranking["cohorts"] == cv.NO_PR, ["events", "loan_months"]].isna().all().all()
    rest = level[level["cohorts"] != cv.NO_PR]
    assert (rest.loc[rest["definition"] != "raw", "events"] % 10 == 0).all()
    b = full.copy()
    b.loc[b.index[b["cohorts"] == cv.PRIMARY][0], "events"] = 12
    with pytest.raises(AssertionError):
        pv.publish_level(b)


def test_alarm_flags_are_blank_where_actual_is_hidden(tmp_path, monkeypatch):
    """Iki modelin alarm esigi birlikte gizli sayiyi daraltmasin: gizli ayda v2 bayragi yazilmaz."""
    months = pd.date_range("2019-01-01", "2022-12-01", freq="MS")
    actual = np.where(np.arange(len(months)) == 40, 25, 200)
    base = pd.DataFrame({"group": "2013-2019", "month": months, "dq30_pct": 2.0, "dq90_pct": 1.0})
    for k in ("raw", "adjusted"):
        base = base.assign(**{f"loans_{k}": 100_000, f"predicted_{k}": 150.0, f"actual_{k}": actual, f"expected_{k}": 13.6,
                              f"alarm_high_{k}": True, f"alarm_low_{k}": False})
    curve = pd.concat([pd.DataFrame({"month": range(1, 25), "defaults": 200}).assign(group="2013-2019", portfolio="covid", definition=k)
                       for k in ("raw", "adjusted")])
    monkeypatch.setattr(cp, "FULL", tmp_path)
    monkeypatch.setattr(cp, "REPORTS", tmp_path)
    curve.to_csv(tmp_path / "realized_curves.csv", index=False)
    pv.pub.publish_performance(base, curve).to_csv(tmp_path / "monthly_performance.csv", index=False)
    full = pd.concat([base.assign(model="v1"), base.drop(columns=["dq30_pct", "dq90_pct"]).assign(model=pv.MAIN)], ignore_index=True)
    t = pv.publish_performance(full)
    v2 = t[t["model"] == pv.MAIN].reset_index(drop=True)
    for k in ("raw", "adjusted"):
        hidden = v2[f"actual_{k}"].isna()
        assert hidden[40] and not hidden.all()
        assert (v2[[f"alarm_high_{k}", f"alarm_low_{k}"]].isna().all(axis=1) == hidden).all()
