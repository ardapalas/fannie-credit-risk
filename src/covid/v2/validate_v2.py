"""2017 dogrulama metrikleri: model-v1 ve model-v2 (uc tohum), karsilastir.metrikler ile. COVID verisine DOKUNMAZ.

Kullanim (proje kokunden, train_v2.py'den sonra):
    python src/covid/v2/validate_v2.py

DIKKAT: model-v2'nin kalibrasyonu 2017'de ogrenildi; kalibre t/g degeri orneklem ici oldugu icin 1,00'dir. model-v1 icin
2017 tamamen gorulmemis bir kusaktir ve kalibrasyonu 2009'dandir. Kalibrasyondan etkilenmeyen kiyas AUC'dir.

Ek kontrol: 2013-2016 kusaklari, 2017 kusagiyla AYNI takvim aylarini yasadi. 2017 kasirgalari (Harvey, Irma, Maria) TX, FL ve PR'de
Kasim 2017 - Mart 2018'de 90+ dalgasi yaratti; model-v2 bu dalgayi egitimde gordu. AUC farkinin ne kadari buradan geliyor?
Cikti: data/covid/v2/full/validation_2017.csv, validation_2017_storms.csv
"""
import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

import v2_paths as vp
from kalibrasyon import uygula
from karsilastir import metrikler
from model_lgbm import hazirla
from stres import model_yukle
from train_v2 import load


def load_model(seed):
    return joblib.load(vp.model_path(seed))


def validation_table(valid, models):
    rows = []
    for name, m in models.items():
        p = m["model"].predict_proba(hazirla(valid, m["kategoriler"]))
        for calibrated, q in ((False, p), (True, uygula(p, m["kalibrasyon"]))):
            rows.append({"model": name, "calibrated": calibrated, "trees": m["model"].best_iteration_, **metrikler(valid, q)})
    return pd.DataFrame(rows)


STORM_STATES, STORM_MONTHS = ("TX", "FL", "PR"), ("2017-11-01", "2018-03-01")


def storm_table(valid, models):
    """Batma AUC'si, kasirga eyalet-aylari ile ve onlarsiz (siralama kalibrasyondan etkilenmez)."""
    y, w = (valid["y"] == 1).to_numpy(), valid["agirlik"].to_numpy()
    storm = (valid["property_state"].isin(STORM_STATES) & pd.to_datetime(valid["ay"]).between(*STORM_MONTHS)).to_numpy()
    p = {n: m["model"].predict_proba(hazirla(valid, m["kategoriler"]))[:, 1] for n, m in models.items()}
    return pd.DataFrame([{"rows": name, "defaults": int(y[k].sum()), **{n: roc_auc_score(y[k], q[k], sample_weight=w[k]) for n, q in p.items()}}
                         for name, k in (("all", np.ones(len(y), bool)), ("without_storm", ~storm), ("storm_only", storm))])


def main():
    valid = load(("dogrulama",))["dogrulama"]
    models = {"v1": model_yukle(), **{f"v2_seed{s}": load_model(s) for s in vp.SEEDS}}
    t, storms = validation_table(valid, models), storm_table(valid, models)
    t.insert(3, "defaults", int((valid["y"] == 1).sum()))
    t.insert(4, "prepayments", int((valid["y"] == 2).sum()))
    (vp.DATA / "full").mkdir(parents=True, exist_ok=True)
    t.to_csv(vp.DATA / "full" / "validation_2017.csv", index=False)
    storms.to_csv(vp.DATA / "full" / "validation_2017_storms.csv", index=False)
    print(storms.round(4).to_string(index=False))
    print(t.set_index(["model", "calibrated"]).T.round(4).to_string())


if __name__ == "__main__":
    main()
