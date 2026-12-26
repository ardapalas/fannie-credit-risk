"""FRED makro serileri, 2004-2022 -> data/covid/macro_covid.parquet (makro.parquet'e DOKUNMAZ).

Kullanim (proje kokunden; .env'de FRED_API_KEY):
    python src/covid/fetch_covid_macro.py             # ceker + eski dosyayla farki yazar
    python src/covid/fetch_covid_macro.py --compare   # sadece fark

Seriler ve aylik donusum fetch_macro.main()'in aynisi. Ocak 2023'e kadar cekilip Aralik 2022'de kesilir: ceyreklik
ev fiyat endeksi son gozlem ayindan ileri doldurulmuyor; kesilmezse Kasim-Aralik 2022 bos kalir ve guncel LTV
sessizce baslangic LTV'sine doner.
"""
import sys

import pandas as pd

import covid_paths as cp
import fetch_macro

FETCH_END = "2023-01-31"
SERIES = ["issizlik_eyalet", "hpi_eyalet", "faiz_30y", "issizlik_abd"]


def trim(macro, end=cp.OBSERVATION_END):
    """Gozlem sonundan sonrasini atar; icinde bosluk varsa hata (sessiz geri dusus olmasin)."""
    m = macro[pd.to_datetime(macro["ay"]) <= end].sort_values(["property_state", "ay"], ignore_index=True)
    empty = m[SERIES].isna().sum()
    if empty.any():
        raise ValueError(f"makroda bos deger var: {empty[empty > 0].to_dict()}")
    return m


def compare(old, new):
    """Kesisen eyalet-aylarda yeni - eski. hpi icin yuzde fark da verilir (endeks seviyesi buyuk)."""
    b = old.merge(new, on=["ay", "property_state"], suffixes=("_old", "_new"))
    rows = []
    for s in SERIES:
        d = (b[f"{s}_new"] - b[f"{s}_old"]).where(b[f"{s}_old"].notna())
        pct = 100 * d / b[f"{s}_old"]
        i = d.abs().idxmax()
        rows.append({"series": s, "n": int(d.notna().sum()), "old_missing": int(b[f"{s}_old"].isna().sum()),
                     "changed_pct": 100 * (d.dropna().abs() > 1e-9).mean(), "mean_diff": d.mean(),
                     "mean_abs_diff": d.abs().mean(), "p99_abs_diff": d.abs().quantile(0.99),
                     "max_abs_diff": d.abs().max(), "max_abs_pct": pct.abs().max(),
                     "max_state": b.loc[i, "property_state"] if d.abs().max() > 0 else "-",
                     "max_month": f"{b.loc[i, 'ay']:%Y-%m}" if d.abs().max() > 0 else "-"})
    return pd.DataFrame(rows)


def main():
    if "--compare" not in sys.argv:
        cp.COVID_TMP.mkdir(parents=True, exist_ok=True)
        tmp = cp.COVID_TMP / "macro_download.parquet"
        with cp.redirected(fetch_macro, BITIS=FETCH_END, CIKTI=tmp):
            fetch_macro.main()
        trim(pd.read_parquet(tmp)).to_parquet(cp.COVID_MACRO, index=False)
        tmp.unlink()
    new = pd.read_parquet(cp.COVID_MACRO)
    old = pd.read_parquet(cp.PROCESSED / "makro.parquet")
    print(f"yeni: {len(new):,} satir, {new['property_state'].nunique()} eyalet, "
          f"{new['ay'].min():%Y-%m} - {new['ay'].max():%Y-%m}")
    cp.FULL.mkdir(parents=True, exist_ok=True)
    t = compare(old, new)
    t.to_csv(cp.FULL / "macro_revision.csv", index=False)
    print(t.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
