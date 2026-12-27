"""model-v2: model-v1 ile AYNI tarif, 2005-2016 kusaklari; Platt kalibrasyonu 2017'nin tamaminda. Uc tohum.

Kullanim (proje kokunden, build_v2_dataset.py'den sonra):
    python src/covid/v2/train_v2.py        # egitilmis tohum atlanir; uzerine YAZILMAZ

Parametreler, ozellik listesi, kategori kurali, %10 kredi bazinda erken durdurma ayirmasi ve kalibrasyon model_lgbm.py /
kalibrasyon.py'den IMPORT edilir. Tohum hem LightGBM'e hem %10 ayirmaya verilir (model-v1'de ikisi de 42).
Bu betik COVID verisine DOKUNMAZ. Cikti (git disi): models/covid/v2/lgbm_v2_seed<tohum>.joblib
"""
import time

import joblib
import lightgbm as lgb

import v2_paths as vp
import covid_paths as cp
import features
from kalibrasyon import ogren
from model_lgbm import PARAMETRELER, hazirla, kategorileri_ogren, kredi_bazli_ayir

EARLY_STOPPING = 100                        # model_lgbm.main'deki deger (orada sabit yazili; testle dogrulanir)


def load(parts=("egitim", "dogrulama")):
    with cp.redirected(features, EGITIM_SETI=vp.TRAINING_SET):
        return features.yukle(parts)


def fit(train, seed, parameters=PARAMETRELER):
    """model_lgbm.main'deki egitim cagrisinin aynisi; yalniz veri ve tohum parametre."""
    categories = kategorileri_ogren(train)
    inner, stopping = kredi_bazli_ayir(train, tohum=seed)
    model = lgb.LGBMClassifier(**{**parameters, "random_state": seed})
    model.fit(hazirla(inner, categories), inner["y"], sample_weight=inner["agirlik"],
              eval_set=[(hazirla(stopping, categories), stopping["y"])], eval_sample_weight=[stopping["agirlik"]],
              callbacks=[lgb.early_stopping(EARLY_STOPPING, verbose=False), lgb.log_evaluation(200)])
    return model, categories


def calibrate(model, categories, valid):
    p = model.predict_proba(hazirla(valid, categories))
    k = ogren(p, valid["y"].to_numpy(), valid["agirlik"].to_numpy())
    assert all(a > 0 for a, _ in k.values()), "donusum monoton degil"
    return k


def main():
    vp.MODELS.mkdir(parents=True, exist_ok=True)
    data = None
    for seed in vp.SEEDS:
        target = vp.model_path(seed)
        if target.exists():
            print(f"tohum {seed}: zaten var, atlaniyor")
            continue
        data = data or load()
        t = time.time()
        model, categories = fit(data["egitim"], seed)
        calibration = calibrate(model, categories, data["dogrulama"])
        tmp = target.with_suffix(".tmp")
        joblib.dump({"model": model, "kategoriler": categories, "kalibrasyon": calibration, "seed": seed}, tmp)
        tmp.replace(target)
        print(f"tohum {seed}: {len(data['egitim']):,} satir, {model.best_iteration_} agac (sinir {PARAMETRELER['n_estimators']}), "
              f"kalibrasyon {calibration}, {time.time() - t:.0f} sn", flush=True)


if __name__ == "__main__":
    main()
