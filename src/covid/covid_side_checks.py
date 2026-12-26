"""README'deki yan bulgu ve kontrollerin kaynagi (toplu; test sonrasi, kesif amacli).

Kullanim (proje kokunden, covid_forecast.py'den sonra):
    python src/covid/covid_side_checks.py
- Yeni hat eski makroyla kayitli sonuclari birebir uretiyor mu (covid_forecast.check)
- Porto Riko: egitim kusaklarinin (2005-2008) aylik batma orani ve ABD issizligi, 2017-07 - 2018-08
- Porto Riko'nun 24 aylik portfoy tahminine etkisi
- Egitimde gorulmeyen sigorta turu olan yeni kredi sayisi
Cikti: data/covid/full/puerto_rico_check.csv, puerto_rico_effect.csv
"""
import duckdb
import pandas as pd

import covid_paths as cp
import covid_forecast as cf
from covid_report import predicted_chain


def puerto_rico_history(con):
    p = cp.PROCESSED.as_posix()
    return con.sql(f"""
        SELECT strftime(a.ay, '%Y-%m') AS month, ANY_VALUE(m.issizlik_abd) AS us_unemployment, COUNT(*) AS loans,
               100 * AVG((a.y = 1)::INT) AS default_pct
        FROM '{p}/kredi_ay.parquet' a JOIN '{p}/tum_krediler.parquet' k USING (kredi_id)
        LEFT JOIN (SELECT DISTINCT ay::DATE AS ay, issizlik_abd FROM '{p}/makro.parquet') m ON m.ay = a.ay
        WHERE k.property_state = 'PR' AND k.ceyrek < '2009' AND a.ay BETWEEN DATE '2017-07-01' AND DATE '2018-08-01'
        GROUP BY 1 HAVING COUNT(*) >= {cp.MIN_LOANS} ORDER BY 1""").df()


def puerto_rico_effect(group):
    d = cf.load_loans(group)
    pf = d[d["in_covid"]].reset_index(drop=True)
    _, loan = predicted_chain(group, pf["kredi_id"], cp.SNAPSHOT)
    p, pr = 100 * loan["pred_default_24"], pf["property_state"].astype(str) == "PR"
    return {"group": group, "loans": len(pf), "pr_loans": int(pr.sum()), "predicted_24_pct": p.mean(),
            "predicted_24_without_pr_pct": p[~pr].mean(), "pr_effect_points": p.mean() - p[~pr].mean()}


def main():
    cf.check()
    con = duckdb.connect()
    h = puerto_rico_history(con)
    cp.FULL.mkdir(parents=True, exist_ok=True)
    h.round(3).to_csv(cp.FULL / "puerto_rico_check.csv", index=False)
    e = pd.DataFrame([puerto_rico_effect(g) for g in cp.GROUPS])
    assert e["pr_loans"].min() >= cp.MIN_LOANS
    e.round(4).to_csv(cp.FULL / "puerto_rico_effect.csv", index=False)
    n = con.sql(f"SELECT COUNT(*) FROM '{cp.COVID_LOANS.as_posix()}/*.parquet' "
                "WHERE ceyrek >= '2013' AND mortgage_insurance_type = '3'").fetchone()[0]
    print(h.round(2).to_string(index=False), "\n", e.round(4).to_string(index=False), f"\nsigorta turu 3: {n} kredi")


if __name__ == "__main__":
    main()
