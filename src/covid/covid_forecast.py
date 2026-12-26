"""Dondurulmus kalibre LightGBM ile COVID donemi tahminleri (test sonrasi, kesif amacli; model DEGISMEZ).

Kullanim (proje kokunden, covid_outcomes.py ve fetch_covid_macro.py'den sonra):
    python src/covid/covid_forecast.py --check    # eski makro ile: ozellikler egitim_seti, olasiliklar test_tahminleri ile ayni mi
    python src/covid/covid_forecast.py            # gercek makro yolu + sabit makro; ay ay kaydeder, kaldigi yerden devam eder

Gercek makro yolu: her ay icin stres.makro_ozellikleri(kredi, makro, baslangic, ay) -> model_lgbm.hazirla ->
kalibrasyon.uygula. Fonksiyonlar IMPORT edilir. Kosullu tahmin: gercek makro yolu Subat 2020'de bilinmiyordu.
Sabit makro: stres.senaryo_calistir, sifir sok; makro portfoy ayinda sabit, yas ilk tahmin ayindan (Mart) baslar.

Cikti (git disi, kredi bazinda): data/covid/scores/<grup>_<YYYY-MM>.parquet (kredi_id, q_default, q_prepay)
      (toplu): data/covid/fixed_macro_curves.csv
"""
import sys
import time

import numpy as np
import pandas as pd

import covid_paths as cp            # once bu: src/data ve src/model yolunu ekler
import covid_outcomes as co
from features import KATEGORIK, OZELLIKLER
from kalibrasyon import uygula
from model_lgbm import hazirla
from stres import makro_ozellikleri, model_yukle, senaryo_calistir

SCORES = cp.COVID / "scores"
FIXED = cp.COVID / "fixed_macro_curves.csv"
FIRST_SCORED = pd.Timestamp("2018-03-01")
HORIZON = 24
CHUNK = 100_000


def month_features(loans, macro, month):
    """O ayin model ozellikleri; yas ve makro mevcut makro_ozellikleri ile, geri kalani kredinin sabit bilgisi."""
    dynamic = makro_ozellikleri(loans, macro, loans["start_month"], month)
    static = loans[[c for c in OZELLIKLER if c not in dynamic.columns]]
    return pd.concat([static, dynamic], axis=1)[OZELLIKLER]


def score(x, m):
    """Kalibre aylik olasiliklar (n, 3): devam, batma, erken kapanis."""
    q = np.concatenate([uygula(m["model"].predict_proba(hazirla(x.iloc[i:i + CHUNK], m["kategoriler"])), m["kalibrasyon"])
                        for i in range(0, len(x), CHUNK)])
    assert (q[:, 0] > 0).all(), "q_batma + q_erken >= 1"
    return q


def chain(monthly_q):
    """Kredi basina zincirleme (stres.senaryo_calistir ile ayni formul). monthly_q: her ay icin (q_batma, q_erken)."""
    s = cif1 = cif2 = None
    for q1, q2 in monthly_q:
        if s is None:
            s, cif1, cif2 = np.ones(len(q1)), np.zeros(len(q1)), np.zeros(len(q1))
        cif1 = cif1 + s * q1
        cif2 = cif2 + s * q2
        s = s * (1 - q1 - q2)
        yield cif1, cif2, s


def load_loans(group):
    """Kredi ozellikleri + olaylar + baslangic ayi; portfoy uyelikleri (covid, precovid)."""
    events, start = co.load(group)
    static = [c for c in OZELLIKLER if c not in ("yas", "issizlik_eyalet", "faiz_farki", "guncel_ltv", "issizlik_degisim")]
    d = pd.concat([pd.read_parquet(cp.COVID_LOANS / f"{q}_loans.parquet", columns=["kredi_id", "ceyrek"] + static)
                   for q in cp.quarters(group)], ignore_index=True)
    d = d.merge(events, on="kredi_id", validate="1:1").merge(start, on="kredi_id", validate="1:1")
    for name, snap in co.SNAPSHOTS.items():
        d[f"in_{name}"] = d["kredi_id"].isin(co.portfolio(events, start, snap)["kredi_id"])
    return d.sort_values("kredi_id", ignore_index=True)


def needed(d, month):
    """O ay tahmin gereken krediler: herhangi bir tanimda riskte olanlar + zincirleme icin portfoyler."""
    last = d[[f"month_{k}" for k in co.DEFINITIONS]].max(axis=1)
    mask = (d["first_month"] <= month) & (month <= last)
    for name, snap in co.SNAPSHOTS.items():
        if snap < month <= snap + pd.DateOffset(months=HORIZON):
            mask |= d[f"in_{name}"]
    return mask


def score_path(group, d, macro, m):
    for month in pd.date_range(FIRST_SCORED, cp.OBSERVATION_END, freq="MS"):
        target = SCORES / f"{group}_{month:%Y-%m}.parquet"
        if target.exists():
            continue
        t = time.time()
        x = d[needed(d, month)]
        q = score(month_features(x, macro, month), m)
        tmp = target.with_suffix(".tmp")
        pd.DataFrame({"kredi_id": x["kredi_id"].to_numpy(), "q_default": q[:, 1], "q_prepay": q[:, 2]}).to_parquet(tmp, index=False)
        tmp.replace(target)
        print(f"{group} {month:%Y-%m}: {len(x):,} satir, {time.time() - t:.0f} sn", flush=True)


def fixed_macro_curve(d, macro, m, snapshot, horizon=HORIZON):
    """Makro snapshot ayinda sabit: sifir soklu senaryo. senaryo_calistir'in 1. ayi verilen yas oldugu icin yas + 1."""
    x = month_features(d, macro, snapshot)
    x["yas"] += 1
    return senaryo_calistir(x, m, ufuk=horizon)


def fixed_macro(group, d, macro, m):
    done = pd.read_csv(FIXED) if FIXED.exists() else pd.DataFrame(columns=["group", "portfolio"])
    for name, snap in co.SNAPSHOTS.items():
        if ((done["group"] == group) & (done["portfolio"] == name)).any():
            continue
        t = time.time()
        e = fixed_macro_curve(d[d[f"in_{name}"]], macro, m, snap).rename_axis("month").reset_index()
        done = pd.concat([done, e.assign(group=group, portfolio=name)], ignore_index=True)
        done.to_csv(FIXED, index=False)
        print(f"{group} {name} sabit makro: {time.time() - t:.0f} sn", flush=True)


def check(month=pd.Timestamp("2019-06-01")):
    """Yeni hat + ESKI makro, 2009-2012 kuslaklari: kayitli egitim_seti ozellikleri ve test_tahminleri ile ayni mi?"""
    old_macro = pd.read_parquet(cp.PROCESSED / "makro.parquet")
    es = pd.read_parquet(cp.PROCESSED / "egitim_seti.parquet", columns=["kredi_id", "ay", "y"] + OZELLIKLER)
    es = es[pd.to_datetime(es["ay"]) == month]
    tt = pd.read_parquet(cp.PROCESSED / "test_tahminleri.parquet", columns=["kredi_id", "ay", "lgbm_kal_batma", "lgbm_kal_erken"])
    tt = tt[pd.to_datetime(tt["ay"]) == month]
    d = load_loans("2005-2012")
    d = d[d["kredi_id"].isin(es["kredi_id"])].reset_index(drop=True)
    assert len(d) == len(es), "egitim setindeki bazi krediler yeni tabloda yok"
    x = month_features(d, old_macro, month)
    ref = es.set_index("kredi_id").loc[d["kredi_id"]].reset_index()
    numeric = [c for c in OZELLIKLER if c not in KATEGORIK]
    gap = max(float(np.nanmax(np.abs(x[c].astype(float) - ref[c].astype(float)))) for c in numeric)
    same_nan = all((x[c].isna() == ref[c].isna()).all() for c in numeric)
    same_cat = all((x[c].astype(str) == ref[c].astype(str)).all() for c in KATEGORIK)
    q = pd.DataFrame(score(x, model_yukle())[:, 1:], columns=["q1", "q2"]).assign(kredi_id=d["kredi_id"])
    b = q.merge(tt, on="kredi_id")
    y_new = np.where(d["month_raw"] == month, d["event_raw"], 0)
    print(f"{month:%Y-%m}: {len(d):,} satir | en buyuk sayisal ozellik farki {gap:.2e} | bosluklar ayni: {same_nan} | "
          f"kategorikler ayni: {same_cat} | y farkli satir: {(y_new != ref['y']).sum()}\n"
          f"olasiliklar ({len(b):,} satir): en buyuk fark batma {(b['q1'] - b['lgbm_kal_batma']).abs().max():.2e}, "
          f"erken {(b['q2'] - b['lgbm_kal_erken']).abs().max():.2e}")
    assert gap < 1e-6 and same_nan and same_cat and len(b) and (b["q1"] - b["lgbm_kal_batma"]).abs().max() < 1e-9


def main():
    if "--check" in sys.argv:
        check()
        return
    SCORES.mkdir(parents=True, exist_ok=True)
    macro, m = pd.read_parquet(cp.COVID_MACRO), model_yukle()
    for g in cp.GROUPS:
        d = load_loans(g)
        print(f"{g}: {len(d):,} kredi | portfoy covid {d['in_covid'].sum():,}, precovid {d['in_precovid'].sum():,}", flush=True)
        score_path(g, d, macro, m)
        fixed_macro(g, d, macro, m)


if __name__ == "__main__":
    main()
