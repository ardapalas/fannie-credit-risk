"""Islenen verinin TOPLU ozeti: ceyrek basina satir/kredi ve erteleme alanlarinin dolulugu.

Kullanim (proje kokunden, prepare_covid_data.py'den sonra):
    python src/covid/covid_data_summary.py
Cikti: data/covid/full/data_quarters.csv, assistance_fill.csv (30'dan az kredili hucreler gizli)
"""
import duckdb
import pandas as pd

import covid_paths as cp

MONTH = "strptime(monthly_reporting_period, '%m%Y')::DATE"


def hide_small(d, count, values):
    """Kucuk hucre kurali: count < 30 ise sayi ve oranlar bos birakilir."""
    d = d.copy()
    small = d[count] < cp.MIN_LOANS
    cols = [count, *values]
    d[cols] = d[cols].astype(float)
    d.loc[small, cols] = float("nan")
    return d


def quarter_summary(con, quarter):
    raw = cp.raw_path(quarter).as_posix()
    loans = (cp.COVID_LOANS / f"{quarter}_loans.parquet").as_posix()
    r = con.sql(f"""
        SELECT COUNT(*) AS raw_rows, COUNT(DISTINCT loan_identifier) AS loans,
               MIN({MONTH}) AS first_month, MAX({MONTH}) AS last_month,
               COUNT(*) FILTER (WHERE {MONTH} = DATE '{cp.SNAPSHOT:%Y-%m-%d}' AND zero_balance_code IS NULL) AS open_2020_02
        FROM '{raw}'""").df()
    r["loan_table_rows"] = con.sql(f"SELECT COUNT(*) FROM '{loans}'").fetchone()[0]
    r["fields"] = len(con.sql(f"SELECT * FROM '{raw}' LIMIT 0").columns)
    r.insert(0, "quarter", quarter)
    return r


def assistance_fill(con, files, group):
    """Kusak yili x ay: alanlarin dolulugu ve F / C paylari (acik kredilere gore, %)."""
    d = con.sql(f"""
        WITH r AS (SELECT regexp_extract(filename, '(\\d{{4}})Q\\d_raw', 1) AS cohort, {MONTH} AS month, *
                   FROM read_parquet({files}, filename=true)
                   WHERE right(monthly_reporting_period, 4) BETWEEN '2020' AND '2022' AND zero_balance_code IS NULL)
        SELECT cohort, month, COUNT(*) AS loans,
               100 * AVG((borrower_assistance_plan IS NOT NULL)::INT) AS field102_filled,
               100 * AVG((alternative_delinquency_resolution IS NOT NULL)::INT) AS field106_filled,
               100 * AVG((loan_holdback_indicator IS NOT NULL)::INT) AS field83_filled,
               100 * AVG(COALESCE(borrower_assistance_plan = 'F', false)::INT) AS forbearance_pct,
               100 * AVG(COALESCE(alternative_delinquency_resolution = 'C', false)::INT) AS covid_deferral_pct,
               100 * AVG(COALESCE(TRY_CAST(current_loan_delinquency_status AS INT) >= 3, false)::INT) AS dq90_pct
        FROM r GROUP BY ALL ORDER BY cohort, month""").df()
    d.insert(0, "group", group)
    return hide_small(d, "loans", [c for c in d.columns if c.endswith(("_filled", "_pct"))])


def main():
    con = duckdb.connect()
    con.execute("SET memory_limit='6GB'")
    quarters, fills = [], []
    for g in cp.GROUPS:
        quarters += [quarter_summary(con, q) for q in cp.quarters(g)]
        fills.append(assistance_fill(con, [cp.raw_path(q).as_posix() for q in cp.quarters(g)], g))
    q, f = pd.concat(quarters, ignore_index=True), pd.concat(fills, ignore_index=True)
    assert (q["loans"] == q["loan_table_rows"]).all(), "ham ve kredi tablosunda kredi sayisi farkli"
    cp.FULL.mkdir(parents=True, exist_ok=True)
    q.to_csv(cp.FULL / "data_quarters.csv", index=False)
    f.round(4).to_csv(cp.FULL / "assistance_fill.csv", index=False)
    print(q.to_string(index=False))
    show = f[f["month"].isin(pd.to_datetime(["2020-03-01", "2020-04-01", "2020-06-01", "2020-07-01", "2020-12-01",
                                             "2021-06-01", "2022-02-01", "2022-12-01"]))]
    for v in ("field102_filled", "field106_filled", "field83_filled", "forbearance_pct", "covid_deferral_pct", "dq90_pct"):
        print(f"\n{v}\n" + show.assign(month=show["month"].dt.strftime("%Y-%m"))
              .pivot(index="cohort", columns="month", values=v).round(2).to_string())


if __name__ == "__main__":
    main()
