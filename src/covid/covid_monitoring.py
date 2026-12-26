"""Izleme: model girdileri ve kalibre batma skoru icin aylik PSI + aylik gerceklesen/tahmin (kesif amacli).

Kullanim (proje kokunden, covid_forecast.py'den sonra):
    python src/covid/covid_monitoring.py

Referans: 2019'un 12 ayindaki acik portfoyun tamami. Dilimler referanstan bir kez ogrenilir ve sabit kalir:
sayisallarda ondaliklar (az degerli degiskenlerde degerlerin kendisi), kategoriklerde kategoriler; bosluk ayri dilim.
PSI = toplam (p - r) * ln(p / r); paylar en az FLOOR alinir (bos dilimde sonsuz cikmasin).
Esikler: 0,10 (izle) ve 0,25 (belirgin kayma).

PSI etiketi gormez. Ikinci sinyal: aylik gerceklesen batma, tahmine gore. Beklenen = tahmin x 2019 ortalama orani;
alarm = gerceklesen, beklenen +- 3 * karekok(beklenen) disinda (Poisson). Iki yon ayri: high = model az, low = model fazla tahmin.

Cikti (toplu): data/covid/full/psi_monthly.csv, psi_crossings.csv, monthly_performance.csv
"""
import duckdb
import numpy as np
import pandas as pd

import covid_paths as cp
import covid_forecast as cf
from covid_data_summary import MONTH
from features import KATEGORIK, OZELLIKLER

THRESHOLDS = (0.10, 0.25)
FLOOR = 1e-4
SCORE = "calibrated_default_score"
REFERENCE = pd.date_range("2019-01-01", "2019-12-01", freq="MS")
MONTHS = pd.date_range("2019-01-01", cp.OBSERVATION_END, freq="MS")
CRISIS_START = pd.Timestamp("2020-03-01")


def psi(reference, current, floor=FLOOR):
    """Iki sayim vektorunden (ayni dilimler) PSI."""
    r = np.maximum(np.asarray(reference, float) / np.sum(reference), floor)
    p = np.maximum(np.asarray(current, float) / np.sum(current), floor)
    return float(np.sum((p - r) * np.log(p / r)))


def learn_bins(values, categorical):
    """Referanstan dilim kurali: ('values', liste) ya da ('edges', ic sinirlar)."""
    v = values.dropna()
    unique = v.unique()
    if categorical or len(unique) <= 10:
        return "values", sorted(unique)
    return "edges", np.unique(np.quantile(v.astype(float), np.linspace(0.1, 0.9, 9)))


def bin_counts(values, rule):
    """Dilim sayimlari; son iki dilim: referansta gorulmeyen deger ve bosluk."""
    kind, spec = rule
    missing = int(values.isna().sum())
    if kind == "values":
        c = values.value_counts()
        known = [int(c.get(k, 0)) for k in spec]
        return np.array(known + [len(values) - missing - sum(known), missing])
    v = values.dropna().astype(float).to_numpy()
    return np.append(np.bincount(np.searchsorted(spec, v, side="left"), minlength=len(spec) + 1), [0, missing])


def monthly_psi(tables, reference_months, categorical=tuple(KATEGORIK)):
    """tables(month) -> o ayin degisken tablosu. Dilimler referansin her 10. satirindan, referans paylari tamamindan."""
    sample = pd.concat([tables(m).iloc[::10] for m in reference_months], ignore_index=True)
    rules = {c: learn_bins(sample[c], c in categorical) for c in sample.columns}
    counts = {}
    for m in MONTHS:
        t = tables(m)
        counts[m] = {c: bin_counts(t[c], rules[c]) for c in rules}
    ref = {c: sum(counts[m][c] for m in reference_months) for c in rules}
    return pd.DataFrame([{"month": m, "variable": c, "psi": psi(ref[c], counts[m][c])} for m in counts for c in rules])


def crossings(p, start=CRISIS_START):
    """Degisken basina: 2019'daki en yuksek PSI, Subat 2020 degeri, esiklerin start'tan itibaren ilk asildigi ay."""
    rows = []
    for v, g in p.groupby("variable", sort=False):
        s = g.set_index("month")["psi"]
        after = s[s.index >= start]
        row = {"variable": v, "max_2019": s[s.index.year == 2019].max(), "psi_2020_02": s[start - pd.DateOffset(months=1)]}
        for th in THRESHOLDS:
            hit = after[after >= th]
            row[f"first_ge_{th:.2f}"] = f"{hit.index[0]:%Y-%m}" if len(hit) else "-"
        row.update(max_after=after.max(), max_month=f"{after.idxmax():%Y-%m}")
        rows.append(row)
    return pd.DataFrame(rows).sort_values("max_after", ascending=False, ignore_index=True)


def add_alarm(d):
    """2019 oranina gore beklenen batma ve 3 sigma alarmi (ham ve arindirilmis tanim)."""
    d = d.sort_values("month", ignore_index=True)
    base = d[d["month"].dt.year == 2019]
    for k in ("raw", "adjusted"):
        ratio = base[f"actual_{k}"].sum() / base[f"predicted_{k}"].sum()
        expected = ratio * d[f"predicted_{k}"]
        d[f"expected_{k}"] = expected
        d[f"alarm_high_{k}"] = d[f"actual_{k}"] > expected + 3 * np.sqrt(expected)
        d[f"alarm_low_{k}"] = d[f"actual_{k}"] < expected - 3 * np.sqrt(expected)
    return d


def read_scores(group, month):
    return pd.read_parquet(cf.SCORES / f"{group}_{month:%Y-%m}.parquet").set_index("kredi_id")


def at_risk(d, month, definition="raw"):
    return (d["first_month"] <= month) & (month <= d[f"month_{definition}"])


def performance(d, group, month):
    q = read_scores(group, month)["q_default"]
    row = {"group": group, "month": month}
    for k in ("raw", "adjusted"):
        x = d[at_risk(d, month, k)]
        row[f"loans_{k}"] = len(x)
        row[f"predicted_{k}"] = float(q.loc[x["kredi_id"]].sum())
        row[f"actual_{k}"] = int(((x[f"month_{k}"] == month) & (x[f"event_{k}"] == 1)).sum())
    return row


def delinquency_share(con, group):
    """Acik kredilerde 30+ ve 90+ gun gecikenlerin payi (%): 90+ etiketinden once gorulen erken belirti."""
    files = [cp.raw_path(q).as_posix() for q in cp.quarters(group)]
    d = con.sql(f"""SELECT {MONTH} AS month,
                           100 * AVG(COALESCE(TRY_CAST(current_loan_delinquency_status AS INT) >= 1, false)::INT) AS dq30_pct,
                           100 * AVG(COALESCE(TRY_CAST(current_loan_delinquency_status AS INT) >= 3, false)::INT) AS dq90_pct
                    FROM read_parquet({files}, union_by_name=true)
                    WHERE zero_balance_code IS NULL AND {MONTH} BETWEEN DATE '{MONTHS[0]:%Y-%m-%d}' AND DATE '{MONTHS[-1]:%Y-%m-%d}'
                    GROUP BY 1 ORDER BY 1""").df()
    return d.assign(month=pd.to_datetime(d["month"]))


def main():
    macro = pd.read_parquet(cp.COVID_MACRO)
    con = duckdb.connect()
    psis, crosses, perf = [], [], []
    for g in cp.GROUPS:
        d = cf.load_loans(g)

        def tables(month):
            x = d[at_risk(d, month)]
            t = cf.month_features(x, macro, month)
            t[SCORE] = read_scores(g, month)["q_default"].loc[x["kredi_id"]].to_numpy()
            return t[OZELLIKLER + [SCORE]]

        p = monthly_psi(tables, REFERENCE)
        psis.append(p.assign(group=g))
        crosses.append(crossings(p).assign(group=g))
        m = add_alarm(pd.DataFrame([performance(d, g, t) for t in MONTHS]))
        perf.append(m.merge(delinquency_share(con, g), on="month"))
        print(f"\n{g}\n" + crosses[-1].round(3).to_string(index=False), flush=True)
        print(perf[-1].drop(columns="group").assign(month=lambda x: x["month"].dt.strftime("%Y-%m")).iloc[::1].round(1).to_string(index=False))
    psis, perf = pd.concat(psis), pd.concat(perf)
    assert perf["loans_raw"].min() >= cp.MIN_LOANS
    psis[["group", "variable", "month", "psi"]].round(5).to_csv(cp.FULL / "psi_monthly.csv", index=False)
    pd.concat(crosses).round(4).to_csv(cp.FULL / "psi_crossings.csv", index=False)
    perf.round(4).to_csv(cp.FULL / "monthly_performance.csv", index=False)


if __name__ == "__main__":
    main()
