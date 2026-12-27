"""model-v2 egitimi: tarif model-v1 ile ayni. SENTETIK veri, kucuk model."""
import hashlib
import inspect
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "covid" / "v2"))
import v2_paths as vp                   # noqa: E402
import prespecified as ps              # noqa: E402
import train_v2 as tv                   # noqa: E402
import validate_v2 as vv                # noqa: E402
import features                         # noqa: E402
import kalibrasyon                      # noqa: E402
import model_lgbm                       # noqa: E402

SMALL = {**model_lgbm.PARAMETRELER, "n_estimators": 20, "min_child_samples": 5, "num_leaves": 4}


def rows(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    d = pd.DataFrame({c: rng.normal(size=n) for c in features.SAYISAL + features.ISARET})
    for c in features.KATEGORIK:
        d[c] = rng.choice(["A", "B"], n)
    u = rng.uniform(size=n)                      # gurultulu: olasiliklar 0/1'e yapismasin
    d["y"] = np.where(u < np.where(d["guncel_ltv"] > 0, 0.15, 0.05), 1, np.where(u > np.where(d["faiz_farki"] > 0, 0.8, 0.95), 2, 0))
    return d.assign(kredi_id=[f"L{i // 3:05d}" for i in range(n)], ay=pd.Timestamp("2010-01-01"), ceyrek="2010Q1",
                    agirlik=np.where(d["y"] == 0, 20.0, 1.0), bolum=np.where(np.arange(n) < 2000, "egitim", "dogrulama"))


def test_recipe_is_imported_from_model_v1():
    assert tv.PARAMETRELER is model_lgbm.PARAMETRELER and tv.fit.__defaults__[0] is model_lgbm.PARAMETRELER
    assert tv.hazirla is model_lgbm.hazirla and tv.kredi_bazli_ayir is model_lgbm.kredi_bazli_ayir
    assert tv.kategorileri_ogren is model_lgbm.kategorileri_ogren and tv.ogren is kalibrasyon.ogren
    assert inspect.signature(model_lgbm.kredi_bazli_ayir).parameters["oran"].default == 0.10
    assert model_lgbm.PARAMETRELER["random_state"] == 42 == vp.MAIN_SEED and len(set(vp.SEEDS)) == 3
    assert int(re.search(r"early_stopping\((\d+)", inspect.getsource(model_lgbm.main)).group(1)) == tv.EARLY_STOPPING


def test_fit_uses_same_features_and_only_changes_seed():
    d = rows()
    model, categories = tv.fit(d[d["bolum"] == "egitim"].reset_index(drop=True), 43, SMALL)
    assert model.feature_name_ == features.OZELLIKLER
    assert not {"ceyrek", "ay", "bolum", "agirlik"} & set(model.feature_name_)
    used = {k: v for k, v in model.get_params().items() if k in SMALL}
    assert used == {**SMALL, "random_state": 43}


def test_load_reads_v2_set_and_restores_v1_path(tmp_path, monkeypatch):
    old = features.EGITIM_SETI
    rows(300).assign(bolum="egitim").to_parquet(tmp_path / "t.parquet", index=False)
    monkeypatch.setattr(vp, "TRAINING_SET", tmp_path / "t.parquet")
    assert len(tv.load()["egitim"]) == 300 and features.EGITIM_SETI == old


def test_training_is_repeatable_saved_once_and_frozen(tmp_path, monkeypatch):
    rows().to_parquet(tmp_path / "t.parquet", index=False)
    monkeypatch.setattr(vp, "TRAINING_SET", tmp_path / "t.parquet")
    monkeypatch.setattr(vp, "MODELS", tmp_path / "models")
    monkeypatch.setattr(vp, "SEEDS", (42, 43))
    monkeypatch.setattr(vp, "REPORTS", tmp_path)
    (tmp_path / "README.md").write_text(f"giris\n{ps.START}\nkural\n{ps.END}\nbulgular", encoding="utf-8")
    small_fit = tv.fit
    monkeypatch.setattr(tv, "fit", lambda train, seed: small_fit(train, seed, SMALL))
    tv.main()
    valid = tv.load(("dogrulama",))["dogrulama"]
    t = vv.validation_table(valid, {f"v2_seed{s}": vv.load_model(s) for s in (42, 43)}).set_index(["model", "calibrated"])
    assert t.loc[("v2_seed42", True), "batma_t/g"] == pytest.approx(1, abs=0.01)          # 2017'de ogrenildi: orneklem ici
    assert t.loc[("v2_seed42", True), "batma_auc"] == pytest.approx(t.loc[("v2_seed42", False), "batma_auc"])
    valid.loc[:200, "property_state"], valid.loc[:200, "ay"] = "TX", pd.Timestamp("2017-12-01")
    storms = vv.storm_table(valid, {"v2": vv.load_model(42)}).set_index("rows")["defaults"]
    assert storms["all"] == storms["without_storm"] + storms["storm_only"] and storms["storm_only"] == (valid.loc[:200, "y"] == 1).sum()
    train = tv.load(("egitim",))["egitim"]
    again, categories = small_fit(train, 42, SMALL)
    x = model_lgbm.hazirla(valid, categories)
    assert (again.predict_proba(x) == vv.load_model(42)["model"].predict_proba(x)).all()
    ps.main()
    tv.main()                                                    # var olan modelin uzerine yazmaz
    readme = tmp_path / "README.md"
    readme.write_text(readme.read_text(encoding="utf-8") + "\nyeni bulgu", encoding="utf-8")
    ps.check()                                                   # bolum disi degisebilir
    readme.write_text(readme.read_text(encoding="utf-8").replace("kural", "baska kural"), encoding="utf-8")
    with pytest.raises(AssertionError, match="degismis"):
        ps.main()                                                # kayit uzerine yazilmaz, hata verir
    readme.write_text(readme.read_text(encoding="utf-8").replace("baska kural", "kural"), encoding="utf-8")
    ps.check()
    vp.model_path(43).write_bytes(b"degisti")
    with pytest.raises(AssertionError, match="degismis"):
        ps.check()


def test_published_prespecified_section_is_unchanged():
    """Depodaki README bolumu, COVID testinden once kaydedilen SHA-256 ile ayni."""
    text = ps.section((vp.REPORTS / "README.md").read_text(encoding="utf-8"))
    saved = (vp.REPORTS / "prespecified_sha256.txt").read_text(encoding="utf-8").split()[0]
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == saved
