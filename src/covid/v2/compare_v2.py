"""model-v1 ve model-v2, COVID donemi: 1. asamanin fonksiyonlariyla ayni yontem (test sonrasi, kesif amacli).

Kullanim (proje kokunden, score_v2.py'den sonra; ~20 dk):
    python src/covid/v2/compare_v2.py

Gerceklesenler, tanimlar ve makro 1. asamadan. Yargi kurallari README'nin 'Onceden belirlenen' bolumundeki gibidir (verdicts).
Kontrol: v1 sayilari 1. asamanin tablolariyla ayni cikmali.
Cikti (toplu, gizleme YOK, git disi): data/covid/v2/full/*.csv. Yayim: publish_v2.py
"""
import joblib
import numpy as np
import pandas as pd
from scipy.special import expit, logit

import v2_paths as vp
import covid_paths as cp
import covid_forecast as cf
import covid_monitoring as cm
import covid_outcomes as co
import covid_report as cr
import prespecified
from kalibrasyon import EPS, uygula
from score_v2 import MAIN_GROUP, fixed_path, scores_dir
from stres import model_yukle
from validate_v2 import load_model

FULL = vp.DATA / "full"
SEED_MODELS = [f"v2_seed{s}" for s in vp.SEEDS]
MAIN = f"v2_seed{vp.MAIN_SEED}"
PRIMARY = "2018-2019"
COHORTS = {"2013-2019": range(2013, 2020), "2013-2016": range(2013, 2017), "2017": range(2017, 2018), "2018-2019": range(2018, 2020)}
NO_PR = "2018-2019 without PR"
PRIMARY_DEFINITIONS = ("raw", "adjusted")
REPLICATES, BOOT_SEED, TIE = 500, 42, 0.05


# ----------------------------------------------------------------- kredi secimi ve skorlar
def cohort_masks(d):
    """Karsilastirilan kredi kumeleri. PR haric yalniz asil kusaklar icin (onceden belirlenen ikincil analiz)."""
    year = d["ceyrek"].str[:4].astype(int)
    masks = {k: year.isin(v).to_numpy() for k, v in COHORTS.items()}
    masks[NO_PR] = masks[PRIMARY] & (d["property_state"].astype(str) != "PR").to_numpy()
    return masks


def model_dir(name):
    return cf.SCORES if name == "v1" else scores_dir(int(name.removeprefix("v2_seed")))


def load_scores(name, group, ids, months):
    """(ay sayisi, kredi, 2) kalibre aylik olasiliklar."""
    folder = model_dir(name)
    return np.stack([pd.read_parquet(folder / f"{group}_{m:%Y-%m}.parquet").set_index("kredi_id").loc[ids, ["q_default", "q_prepay"]].to_numpy(float)
                     for m in months])


def uncalibrate(q, calibration):
    """Platt'in tersi: p_k = sigmoid((logit(q_k) - b_k) / a_k)."""
    return np.stack([expit((logit(np.clip(q[..., k - 1], EPS, 1 - EPS)) - calibration[k][1]) / calibration[k][0]) for k in (1, 2)], axis=-1)


def recalibrate(p, calibration):
    full = np.concatenate([1 - p.sum(-1, keepdims=True), p], axis=-1)
    return uygula(full.reshape(-1, 3), calibration).reshape(full.shape)[..., 1:]


# ----------------------------------------------------------------- seviye
def cumulative(q):
    """Kredi basina birikimli olasiliklar: {ufuk: (batma, erken)} + ortalama egri icin aylik (batma, erken) matrisi."""
    return [(c1, c2) for c1, c2, _ in cf.chain((m[:, 0], m[:, 1]) for m in q)]


def level_rows(d, masks, q, snapshot, definitions, tags):
    path = cumulative(q)
    rows, curves = [], []
    for name, mask in masks.items():
        x = d[mask]
        for t, (c1, c2) in enumerate(path, start=1):
            curves.append({**tags, "cohorts": name, "month": t, "batma": c1[mask].mean(), "erken": c2[mask].mean()})
        for k in definitions:
            real = co.realized_curve(x, k, snapshot)
            for h in co.HORIZONS:
                for event, column, count, j in (("default", "batma", "defaults", 0), ("prepay", "erken", "prepayments", 1)):
                    a, b = path[h - 1][j][mask].mean(), real.loc[h, column]
                    rows.append({**tags, "cohorts": name, "definition": k, "horizon": h, "event": event, "loans": len(x),
                                 "events": int(real.loc[:h, count].sum()), "predicted_pct": 100 * a, "realized_pct": 100 * b, "ratio": a / b,
                                 "distance": abs(np.log(a / b))})
    return rows, curves


# ----------------------------------------------------------------- siralama
def ranking_rows(d, masks, q, portfolio, snapshot, tags):
    """covid_report.ranking, bellekteki skorlarla."""
    rows = []
    months = cr.window(snapshot)
    for name, mask in masks.items():
        x = d[mask].reset_index(drop=True)
        frames = {m: pd.DataFrame(q[i][mask], columns=["q_default", "q_prepay"], index=x["kredi_id"]) for i, m in enumerate(months)}
        with cp.redirected(cr, read_scores=lambda group, m: frames[m]):
            rows.append(cr.ranking("-", x, portfolio, snapshot).drop(columns=["group", "portfolio"]).assign(cohorts=name, **tags))
    return pd.concat(rows, ignore_index=True)


# ----------------------------------------------------------------- bootstrap
class MonthRanks:
    """Bir ayin riskteki kredileri icin agirlikli AUC (esitlikler yarim sayilir)."""

    def __init__(self, loans, positive, scores):
        self.loans, self.positive = loans, positive
        self.ranks = [np.unique(s, return_inverse=True)[1] for s in scores]

    def auc(self, weights):
        w = weights[self.loans]
        pos, neg = np.where(self.positive, w, 0), np.where(self.positive, 0, w)
        n1, n0 = pos.sum(), neg.sum()
        if n1 == 0 or n0 == 0:
            return n1, [np.nan] * len(self.ranks)
        out = []
        for r in self.ranks:
            p, n = np.bincount(r, pos), np.bincount(r, neg)
            out.append(float((p * (np.cumsum(n) - n / 2)).sum() / (n1 * n0)))
        return n1, out


def within_month(ranks, weights):
    """Aylarin AUC'si, olay sayisiyla agirlikli (covid_report.ranking'deki auc_within_month)."""
    n, a = zip(*(r.auc(weights) for r in ranks))
    n, a = np.array(n, float), np.array(a)
    ok = ~np.isnan(a[:, 0])
    return (a[ok] * n[ok, None]).sum(0) / n[ok].sum()


def bootstrap(d, mask, q_v1, q_v2, snapshot, replicates=REPLICATES):
    """Ayni ay ici batma AUC farki (v2 - v1): krediler yeniden orneklenir, iki model ayni orneklemde."""
    x, a, b = d[mask].reset_index(drop=True), q_v1[:, mask, 0], q_v2[:, mask, 0]
    ranks = {}
    for k in PRIMARY_DEFINITIONS:
        ranks[k] = []
        for i, m in enumerate(cr.window(snapshot)):
            loans = np.flatnonzero((x[f"month_{k}"] >= m).to_numpy())
            y = ((x[f"month_{k}"] == m) & (x[f"event_{k}"] == 1)).to_numpy()[loans]
            ranks[k].append(MonthRanks(loans, y, [a[i][loans], b[i][loans]]))
    rng, n = np.random.default_rng(BOOT_SEED), len(x)
    diff = {k: [] for k in ranks}
    for _ in range(replicates):
        w = np.bincount(rng.integers(n, size=n), minlength=n).astype(float)
        for k in ranks:
            v1, v2 = within_month(ranks[k], w)
            diff[k].append(v2 - v1)
    rows = []
    for k in ranks:
        v1, v2 = within_month(ranks[k], np.ones(n))
        low, high = np.percentile(diff[k], [2.5, 97.5])
        rows.append({"definition": k, "auc_v1": v1, "auc_v2": v2, "difference": v2 - v1, "low": low, "high": high, "replicates": replicates})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------- onceden belirlenen yargi kurallari
def ranking_verdict(boot, seed_auc):
    """boot: tanim basina fark ve aralik; seed_auc: {tanim: uc tohumun ay ici AUC'si}."""
    b = boot.set_index("definition")
    if any(abs(b.loc[k, "difference"]) < max(seed_auc[k]) - min(seed_auc[k]) for k in PRIMARY_DEFINITIONS):
        return "ayirt edilemez"
    if all(b.loc[k, "low"] > 0 for k in PRIMARY_DEFINITIONS):
        return "v2 daha iyi"
    if all(b.loc[k, "high"] < 0 for k in PRIMARY_DEFINITIONS):
        return "v1 daha iyi"
    return "sonuc yok ya da tanima bagli"


def level_verdict(v1, v2):
    """v1, v2: {tanim: |ln oran|}. 0,05'ten kucuk fark esitliktir; bes tanimda da ayni model yakin olmali."""
    side = {0 if abs(v1[k] - v2[k]) < TIE else np.sign(v1[k] - v2[k]) for k in v1}
    return {frozenset({1}): "v2 daha iyi", frozenset({-1}): "v1 daha iyi", frozenset({0}): "esit"}.get(frozenset(side), "tanima bagli")


def verdicts(level, ranking, boots):
    rows = []
    for name in (PRIMARY, NO_PR):
        r = ranking[(ranking["portfolio"] == "covid") & (ranking["cohorts"] == name) & (ranking["horizon"] == 24) & (ranking["event"] == "default")]
        seeds = {k: r.loc[(r["definition"] == k) & r["model"].isin(SEED_MODELS), "auc_within_month"].tolist() for k in PRIMARY_DEFINITIONS}
        x = level[(level["portfolio"] == "covid") & (level["cohorts"] == name) & (level["horizon"] == 24) & (level["event"] == "default")
                  & (level["calibration"] == "own")]
        distance = {m: x[x["model"] == m].set_index("definition")["distance"].to_dict() for m in ("v1", MAIN)}
        rows.append({"cohorts": name, "ranking": ranking_verdict(boots[boots["cohorts"] == name], seeds), "level": level_verdict(distance["v1"], distance[MAIN]),
                     **{f"seed_spread_{k}": max(v) - min(v) for k, v in seeds.items()}})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------- model basina is
def calibration_of(name):
    return (model_yukle() if name == "v1" else load_model(int(name.removeprefix("v2_seed"))))["kalibrasyon"]


def evaluate(name, group, portfolio):
    d, snapshot = cf.load_loans(group), co.SNAPSHOTS[portfolio]
    d = d[d[f"in_{portfolio}"]].reset_index(drop=True)
    main = group == MAIN_GROUP and portfolio == "covid"
    masks = cohort_masks(d) if main else {group: np.ones(len(d), bool)}
    definitions = list(co.DEFINITIONS) if portfolio == "covid" else ["raw"]
    q = load_scores(name, group, d["kredi_id"], cr.window(snapshot))
    tags = {"model": name, "portfolio": portfolio}
    level, curves = level_rows(d, masks, q, snapshot, definitions, {**tags, "calibration": "own"})
    if main:
        own = calibration_of(name)
        p = uncalibrate(q, own)
        assert np.abs(recalibrate(p, own) - q).max() < 1e-9, "Platt tersi tutmuyor"
        variants = {"none": p, **({"v1": recalibrate(p, calibration_of("v1"))} if name != "v1" else {})}
        for kind, z in variants.items():
            level += level_rows(d, masks, z, snapshot, definitions, {**tags, "calibration": kind})[0]
    return level, curves, ranking_rows(d, masks, q, portfolio, snapshot, tags)


def check_against_stage1(level, ranking):
    """v1: 1. asamanin (yayimlanmamis, tam) tablolariyla ayni."""
    old = pd.read_csv(cp.FULL / "level_comparison.csv").rename(columns={"group": "cohorts"})
    new = level[(level["model"] == "v1") & (level["calibration"] == "own")]
    keys = ["cohorts", "portfolio", "definition", "horizon", "event"]
    b = old.merge(new, on=keys)
    assert len(b) == len(old) and (b["predicted_real_macro_pct"] - b["predicted_pct"]).abs().max() < 1e-4
    assert (b["realized_pct_x"] - b["realized_pct_y"]).abs().max() < 1e-4
    r = pd.read_csv(cp.FULL / "ranking_auc.csv").rename(columns={"group": "cohorts"}).merge(ranking[ranking["model"] == "v1"], on=keys)
    assert len(r) == len(old) and (r["events_x"] == r["events_y"]).all()
    assert max((r[f"{c}_x"] - r[f"{c}_y"]).abs().max() for c in ("auc", "auc_within_month")) < 1e-4
    print(f"v1 kontrolu: {len(b)} seviye ve {len(r)} siralama satiri 1. asamayla ayni", flush=True)


def monitoring(macro):
    """Skor PSI'si (referans 2019) ve aylik gerceklesen/tahmin alarmi, v2 tohum 42. v1 icin 1. asamanin tablolari."""
    psis, perfs = [], []
    with cp.redirected(cf, SCORES=scores_dir(vp.MAIN_SEED)):
        for g in cp.GROUPS:
            d = cf.load_loans(g)
            tables = lambda m: pd.DataFrame({cm.SCORE: cm.read_scores(g, m)["q_default"].loc[d.loc[cm.at_risk(d, m), "kredi_id"]].to_numpy()})   # noqa: E731, B023
            psis.append(cm.monthly_psi(tables, cm.REFERENCE).assign(group=g, model=MAIN))
            perfs.append(cm.add_alarm(pd.DataFrame([cm.performance(d, g, t) for t in cm.MONTHS])).assign(model=MAIN))
    old = pd.read_csv(cp.FULL / "psi_monthly.csv", parse_dates=["month"])
    psi = pd.concat([old[old["variable"] == cm.SCORE].assign(model="v1"), *psis], ignore_index=True)
    perf = pd.concat([pd.read_csv(cp.FULL / "monthly_performance.csv", parse_dates=["month"]).assign(model="v1"), *perfs], ignore_index=True)
    cross = pd.concat([cm.crossings(x).assign(group=g, model=m) for (g, m), x in psi.groupby(["group", "model"], sort=False)])
    return psi, cross, perf


def channels(group, macro):
    d = cf.load_loans(group)
    pf = d[d["in_covid"]].reset_index(drop=True)
    return cr.macro_channels(pf, macro, load_model(vp.MAIN_SEED), cp.SNAPSHOT).assign(group=group, model=MAIN)


def main():
    prespecified.check()
    FULL.mkdir(parents=True, exist_ok=True)
    macro = pd.read_parquet(cp.COVID_MACRO)
    jobs = [(m, MAIN_GROUP, "covid") for m in ["v1"] + SEED_MODELS]
    jobs += [(m, g, p) for m in ("v1", MAIN) for g, p in ((MAIN_GROUP, "precovid"), ("2005-2012", "covid"), ("2005-2012", "precovid"))]
    done = joblib.Parallel(n_jobs=3)(joblib.delayed(evaluate)(*j) for j in jobs)
    level, curves = (pd.DataFrame([r for x in done for r in x[i]]) for i in (0, 1))
    ranking = pd.concat([x[2] for x in done], ignore_index=True)
    check_against_stage1(level, ranking)

    d = cf.load_loans(MAIN_GROUP)
    d = d[d["in_covid"]].reset_index(drop=True)
    masks, months = cohort_masks(d), cr.window(cp.SNAPSHOT)
    q1, q2 = (load_scores(m, MAIN_GROUP, d["kredi_id"], months) for m in ("v1", MAIN))
    boots = pd.concat([bootstrap(d, masks[k], q1, q2, cp.SNAPSHOT).assign(cohorts=k) for k in (PRIMARY, NO_PR)], ignore_index=True)
    psi, cross, perf = monitoring(macro)
    old = pd.read_csv(cp.FULL / "macro_channels.csv").assign(model="v1")
    out = {"level": level, "predicted_curves": curves, "ranking": ranking, "bootstrap": boots, "verdicts": verdicts(level, ranking, boots),
           "score_psi": psi, "score_psi_crossings": cross, "monthly_performance": perf,
           "macro_channels": pd.concat([old, *(channels(g, macro) for g in cp.GROUPS)], ignore_index=True)}
    for k, t in out.items():
        t.to_csv(FULL / f"{k}.csv", index=False)
    print(boots.round(4).to_string(index=False), "\n", out["verdicts"].round(4).to_string(index=False))


if __name__ == "__main__":
    import compare_v2                   # alt surecler evaluate'i modul adiyla bulsun (__main__ aktarilamiyor)
    compare_v2.main()
