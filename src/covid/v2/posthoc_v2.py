"""SONRADAN EKLENEN analiz (onceden belirlenmedi): model-v2'nin Mart 2020 ve Ekim-Kasim 2021 sicramasi nereden geliyor?

Kullanim (proje kokunden, compare_v2.py'den sonra; publish_v2.py'den once):
    python src/covid/v2/posthoc_v2.py

Bulgu: Irma Kasirgasi'ndan sonra (Kas 2017 - Oca 2018) Florida'da issizlik %3,9-4,1 idi. model-v2 "Florida + %4,0 issizlik"i yuksek
batmayla eslestirmis; ayni deger COVID'de iki kez daha goruldu. Yeniden egitim ya da ayar YAPILMAZ, yalniz etkisi olculur.
Cikti (toplu): data/covid/v2/full/posthoc_*.csv
"""
import numpy as np
import pandas as pd

import v2_paths as vp
import covid_paths as cp
import covid_forecast as cf
import covid_report as cr
from compare_v2 import FULL, MAIN, PRIMARY, PRIMARY_DEFINITIONS, SEED_MODELS, cohort_masks, level_rows, load_scores, ranking_rows
from score_v2 import MAIN_GROUP

STATE = "FL"
WITHOUT = f"{PRIMARY} without {STATE}"
BANDS = ((3.0, 3.4), (3.5, 3.8), (3.9, 3.9), (4.0, 4.0), (4.1, 4.1), (4.2, 4.9))   # eyalet issizligi, %


def training_rate(t):
    """v2 egitim seti, 2016-06'dan sonra: eyaletin aylik batma orani, issizlik araligina gore."""
    x = t[(t["bolum"] == "egitim") & (t["property_state"].astype(str) == STATE) & (pd.to_datetime(t["ay"]) >= "2016-06-01")]
    u, rows = x["issizlik_eyalet"].round(1), []
    for low, high in BANDS:
        z = x[u.between(low, high)]
        rows.append({"state": STATE, "unemployment_from": low, "unemployment_to": high, "training_defaults": int((z["y"] == 1).sum()),
                     "monthly_default_pct": round(100 * (z["y"] == 1).sum() / z["agirlik"].sum(), 3)})
    return pd.DataFrame(rows)


def monthly_share(d, scores, months, macro, state=STATE):
    """COVID portfoyunde ay basina beklenen batma (kosullu aylik olasiliklarin toplami): eyalet ve digerleri.
    PR'nin eyalet makrosu yok; modelin gordugu deger ABD oranidir."""
    in_state = (d["property_state"].astype(str) == state).to_numpy()
    if state not in set(macro["property_state"]):
        macro = macro.drop_duplicates("ay").assign(property_state=state, issizlik_eyalet=lambda x: x["issizlik_abd"])
    u = macro[macro["property_state"] == state].assign(ay=lambda x: pd.to_datetime(x["ay"])).set_index("ay")["issizlik_eyalet"]
    return pd.DataFrame([{"model": n, "month": f"{m:%Y-%m}", "state": state, "state_unemployment": u[m],
                          "expected_in_state": round(q[i][in_state, 0].sum(), 1), "expected_elsewhere": round(q[i][~in_state, 0].sum(), 1)}
                         for n, q in scores.items() for i, m in enumerate(months)])


def main():
    d, months = cf.load_loans(MAIN_GROUP), cr.window(cp.SNAPSHOT)
    d = d[d["in_covid"]].reset_index(drop=True)
    base = cohort_masks(d)[PRIMARY]
    masks = {PRIMARY: base, WITHOUT: base & (d["property_state"].astype(str) != STATE).to_numpy()}
    scores, level, ranking = {}, [], []
    for name in ["v1"] + SEED_MODELS:
        q = load_scores(name, MAIN_GROUP, d["kredi_id"], months)
        level += level_rows(d, masks, q, cp.SNAPSHOT, PRIMARY_DEFINITIONS, {"model": name})[0]
        if name in ("v1", MAIN):
            scores[name] = q
        ranking.append(ranking_rows(d, masks, q, "covid", cp.SNAPSHOT, {"model": name}))
    level, ranking = pd.DataFrame(level), pd.concat(ranking, ignore_index=True)
    pick = lambda t: t[(t["horizon"] == 24) & (t["event"] == "default") & t["definition"].isin(PRIMARY_DEFINITIONS)]   # noqa: E731
    effect = pick(level).merge(pick(ranking)[["model", "cohorts", "definition", "auc_within_month"]], on=["model", "cohorts", "definition"], validate="1:1")
    t = pd.read_parquet(vp.TRAINING_SET, columns=["property_state", "issizlik_eyalet", "y", "agirlik", "ay", "bolum"])
    macro = pd.read_parquet(cp.COVID_MACRO)
    out = {"posthoc_state_effect": effect, "posthoc_state_training": training_rate(t),
           "posthoc_state_monthly": pd.concat([monthly_share(d, scores, months, macro, s) for s in (STATE, "PR")])}
    state_events = effect.pivot_table(index=["model", "definition"], columns="cohorts", values="events")
    assert (state_events[PRIMARY] - state_events[WITHOUT]).min() >= cp.MIN_LOANS     # cikarmayla kucuk hucre bulunamaz
    for k, x in out.items():
        x.to_csv(FULL / f"{k}.csv", index=False)
        print(k, "\n", x.drop(columns=["loans", "horizon", "event"], errors="ignore").round(4).to_string(index=False))


if __name__ == "__main__":
    main()
