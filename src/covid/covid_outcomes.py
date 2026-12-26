"""Gerceklesen sonuclar: portfoyler, batma tanimlari, birikimli oranlar (test sonrasi, kesif amacli).

Kullanim (proje kokunden, prepare_covid_data.py'den sonra):
    python src/covid/covid_outcomes.py

Tanimlar (hepsi prepare_data.sonuclar ile hesaplanir; muaf aylarin gecikmesi once '00' yapilir):
  raw            ilk 90+ ayi ya da zararli kapanis (mevcut tanim, muafiyet yok)
  adjusted       ANA arindirilmis tanim: o ay alan 102 = F veya alan 106 = C ise 90+ sayilmaz.
                 Erteleme bitince hala 90+ ise o ay batma sayilir.
  grace3         adjusted + F bittikten sonraki 3 ay da muaf (F cikisi ile C kaydi arasindaki gecikme)
  c_onset        F aylari + C'nin yalnizca ILK ayi muaf (C bayragi kalici; sonraki gercek batmalari gizlemesin)
  ever_assisted  pencerede F/C almis kredinin hicbir 90+ ayi sayilmaz (alt sinir)
Zararli kapanis butun tanimlarda batmadir: kayip gerceklesmistir.
Muafiyet yalniz Mart 2020 ve sonrasina uygulanir; boylece Subat 2020 portfoyu butun tanimlarda aynidir.

Cikti: data/covid/events_<grup>.parquet, start_<grup>.parquet (kredi bazinda, git disi);
       data/covid/full/ altinda toplu tablolar.
"""
import duckdb
import pandas as pd

import covid_paths as cp            # once bu: src/data ve src/model yolunu ekler
import build_dataset
import prepare_data
from covid_data_summary import MONTH

DEFINITIONS = {
    "raw": "false",
    "adjusted": "f OR c",
    "grace3": "f_recent OR c",
    "c_onset": "f OR c_first",
    "ever_assisted": "assisted",
}
HORIZONS = (12, 24)
SNAPSHOTS = {"covid": cp.SNAPSHOT, "precovid": pd.Timestamp("2018-02-01")}   # precovid: karsilastirma portfoyu
OUTCOMES = ["current", "dq_30_60", "dq_90_plus", "prepaid", "loss_closure", "other"]


def group_files(group):
    return [cp.raw_path(q).as_posix() for q in cp.quarters(group)]


# ----------------------------------------------------------------- batma tanimlari
def flags_table(con, files):
    """Gecici tablo 'flags': kredi-ay gecikmesi + erteleme durumlari (Mart 2020 oncesi hepsi false)."""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE flags AS
        WITH r AS (
            SELECT loan_identifier, monthly_reporting_period, current_loan_delinquency_status, zero_balance_code,
                   {MONTH} AS month,
                   COALESCE(borrower_assistance_plan = 'F', false) AND {MONTH} > DATE '{cp.SNAPSHOT:%Y-%m-%d}' AS f,
                   COALESCE(alternative_delinquency_resolution = 'C', false) AS c
            FROM read_parquet({files}, union_by_name=true)
            WHERE {MONTH} <= DATE '{cp.OBSERVATION_END:%Y-%m-%d}' OR zero_balance_code IS NOT NULL)
        SELECT *,
               bool_or(f) OVER (PARTITION BY loan_identifier ORDER BY month
                                RANGE BETWEEN INTERVAL 3 MONTH PRECEDING AND CURRENT ROW) AS f_recent,
               c AND NOT COALESCE(lag(c) OVER (PARTITION BY loan_identifier ORDER BY month), false) AS c_first,
               bool_or((f OR c) AND month <= DATE '{cp.OBSERVATION_END:%Y-%m-%d}')
                   OVER (PARTITION BY loan_identifier) AS assisted
        FROM r""")


def events_for(con, definition, tmp_dir):
    """Tanima gore olaylar: muaf aylarin gecikmesi '00' yapilir, sonra mevcut sonuclar() calisir."""
    tmp = (tmp_dir / f"flags_{definition}.parquet").as_posix()
    con.execute(f"""
        COPY (SELECT loan_identifier, monthly_reporting_period, zero_balance_code,
                     CASE WHEN {DEFINITIONS[definition]} THEN '00'
                          ELSE current_loan_delinquency_status END AS current_loan_delinquency_status
              FROM flags) TO '{tmp}' (FORMAT parquet)""")
    try:
        with cp.redirected(prepare_data, KESIM=cp.OBSERVATION_END):
            s = prepare_data.sonuclar(con, tmp)
    finally:
        (tmp_dir / f"flags_{definition}.parquet").unlink(missing_ok=True)
    code = s["olay"].map({"batti": 1, "erken_kapatti": 2, "sansurlu": 0}).astype("int8")
    return pd.DataFrame({"kredi_id": s["kredi_id"], f"event_{definition}": code, f"month_{definition}": s["olay_ay"]})


def build_events(con, group):
    """Kredi basina her tanim icin (olay kodu, olay/sansur ayi) + ham batma ayindaki F / C durumu."""
    flags_table(con, group_files(group))
    out = None
    for d in DEFINITIONS:
        e = events_for(con, d, cp.COVID_TMP)
        out = e if out is None else out.merge(e, on="kredi_id", validate="1:1")
    status = con.sql("SELECT loan_identifier AS kredi_id, month AS month_raw, f, c, "
                     "assisted "
                     "FROM flags").df()
    status["month_raw"] = pd.to_datetime(status["month_raw"])
    out = out.merge(status, on=["kredi_id", "month_raw"], how="left", validate="1:1")
    return out.sort_values("kredi_id", ignore_index=True)


def build_start_months(con, group):
    """Kredi baslangic ayi: build_dataset.kredi_ay_olustur'un yas kurali (ay - yas)."""
    raw_dir = cp.raw_path(cp.quarters(group)[0]).parent
    panel = cp.COVID_TMP / f"panel_{group}.parquet"
    with cp.redirected(build_dataset, RAW=(raw_dir / "*_raw.parquet").as_posix(),
                       KREDI=(cp.COVID_LOANS / "*_loans.parquet").as_posix(), KREDI_AY=panel.as_posix()):
        build_dataset.kredi_ay_olustur(con)
    s = con.sql(f"""SELECT kredi_id, MIN((ay - to_months(yas::INT))::DATE) AS start_month, MIN(ay) AS first_month
                    FROM '{panel.as_posix()}' GROUP BY 1 ORDER BY 1""").df()
    s[["start_month", "first_month"]] = s[["start_month", "first_month"]].apply(pd.to_datetime)
    return s, panel


# ----------------------------------------------------------------- birikimli oranlar
def portfolio(events, start, snapshot):
    """snapshot ayinda acik, o ay dahil hic olay yasamamis (ham tanim) krediler.
    first_month: kredi-ay tablosundaki ilk ay; snapshot'tan sonra raporlanmaya baslayan kredi portfoyde degildir."""
    d = events.merge(start, on="kredi_id")
    return d[(d["month_raw"] > snapshot) & (d["first_month"] <= snapshot)].reset_index(drop=True)


def realized_curve(d, definition, snapshot, horizon=24):
    """Riskteki krediler uzerinden aylik olay paylari -> birikim (stres.gerceklesen ile ayni formul)."""
    t = ((d[f"month_{definition}"].dt.year - snapshot.year) * 12 + d[f"month_{definition}"].dt.month - snapshot.month)
    ev, months = d[f"event_{definition}"], range(1, horizon + 1)
    risk = pd.Series([(t >= m).sum() for m in months], index=months, dtype=float)
    n1, n2 = (pd.Series([((t == m) & (ev == k)).sum() for m in months], index=months, dtype=float) for k in (1, 2))
    h1, h2 = n1 / risk, n2 / risk
    s_before = (1 - h1 - h2).cumprod().shift(1, fill_value=1.0)
    return pd.DataFrame({"at_risk": risk, "defaults": n1, "prepayments": n2,
                         "batma": (s_before * h1).cumsum(), "erken": (s_before * h2).cumsum()}).rename_axis("month")


def default_status(d, snapshot, horizon):
    """Ham tanimla batanlarin batma ayindaki durumu: F ya da C, ikisi de degil.
    F ve C ayri verilmez: 2005-2012'de "C (F degil)" 30 kredinin altinda (kucuk hucre kurali)."""
    end = snapshot + pd.DateOffset(months=horizon)
    x = d[(d["event_raw"] == 1) & (d["month_raw"] <= end)]
    f, c = x["f"].fillna(False).astype(bool), x["c"].fillna(False).astype(bool)
    counts = {"F_or_C": f | c, "neither": ~(f | c)}
    n = len(x)
    row = {"horizon": horizon, "portfolio": len(d), "raw_defaults": n, "raw_default_pct": 100 * n / len(d)}
    for k, m in counts.items():
        row[k], row[f"{k}_pct"] = int(m.sum()), 100 * m.mean()
    row["raw_default_pct_from_F_or_C"] = 100 * (f | c).sum() / len(d)
    row["ever_assisted_by_2022_12_pct"] = 100 * x["assisted"].fillna(False).astype(bool).mean()
    return row


def outcome_after_90(con, files, start, end, k):
    """Ilk 90+ ayi [start, end] icinde olan kredilerin k ay sonraki durumu (sayilar)."""
    loss = "', '".join(prepare_data.ZARAR_KODLARI)
    return con.sql(f"""
        WITH r AS (SELECT loan_identifier AS id, {MONTH} AS month, zero_balance_code AS zb,
                          TRY_CAST(current_loan_delinquency_status AS INT) AS dq,
                          COALESCE(alternative_delinquency_resolution = 'C', false) AS c
                   FROM read_parquet({files}, union_by_name=true)),
             d AS (SELECT id, MIN(month) AS m90 FROM r WHERE dq >= 3 GROUP BY 1
                   HAVING m90 BETWEEN DATE '{start}' AND DATE '{end}'),
             z AS (SELECT id, MAX(zb) AS zb, MIN(month) AS closed FROM r WHERE zb IS NOT NULL GROUP BY 1),
             s AS (SELECT d.id,
                          CASE WHEN z.closed <= (m90 + INTERVAL {k} MONTH) THEN
                                    CASE WHEN z.zb IN ('{loss}') THEN 'loss_closure'
                                         WHEN z.zb = '01' THEN 'prepaid' ELSE 'other' END
                               WHEN r.dq = 0 THEN 'current' WHEN r.dq IN (1, 2) THEN 'dq_30_60'
                               WHEN r.dq >= 3 THEN 'dq_90_plus' ELSE 'other' END AS outcome,
                          COALESCE(r.c, false) AS c
                   FROM d LEFT JOIN z USING (id)
                   LEFT JOIN r ON r.id = d.id AND r.month = (m90 + INTERVAL {k} MONTH)::DATE)
        SELECT outcome, COUNT(*) AS n, SUM((outcome = 'current' AND c)::INT) AS with_c FROM s GROUP BY 1
    """).df().set_index("outcome")


# 18 aylik izleme COVID'e tasmasin diye COVID oncesi pencere Agustos 2018'de biter.
PERIODS = [("COVID", "2020-04-01", "2020-12-01", ("2013-2019", "2005-2012")),
           ("Pre-COVID", "2017-03-01", "2018-08-01", ("2013-2019", "2005-2012")),
           ("Crisis", "2008-01-01", "2010-12-01", ("2005-2012",))]


def outcome_table(con):
    rows = []
    for name, a, b, groups in PERIODS:
        for g in groups:
            for k in (12, 18):
                t = outcome_after_90(con, group_files(g), a, b, k)
                n = int(t["n"].sum())
                assert n >= cp.MIN_LOANS
                rows.append({"period": name, "first_90_from": a[:7], "first_90_to": b[:7], "group": g, "months_after": k,
                             "loans": n, **{f"{o}_pct": 100 * t["n"].get(o, 0) / n for o in OUTCOMES},
                             "current_with_C_pct": 100 * t["with_c"].sum() / n})
    return pd.DataFrame(rows)


def load(group):
    return (pd.read_parquet(cp.COVID / f"events_{group}.parquet"), pd.read_parquet(cp.COVID / f"start_{group}.parquet"))


def main():
    con = duckdb.connect()
    con.execute(f"SET memory_limit='8GB'; SET temp_directory='{(cp.COVID_TMP / 'duck').as_posix()}'")
    curves, statuses = [], []
    for g in cp.GROUPS:
        events = build_events(con, g)
        start, panel = build_start_months(con, g)
        events.to_parquet(cp.COVID / f"events_{g}.parquet", index=False)
        start.to_parquet(cp.COVID / f"start_{g}.parquet", index=False)
        for name, snap in SNAPSHOTS.items():
            pf = portfolio(events, start, snap)
            # Kontrol: olay tablosundan sayilan risk = kredi-ay tablosundaki satirlar
            con.register("pf", pf[["kredi_id"]])
            check = con.sql(f"""SELECT ay, COUNT(*) AS n, SUM((y = 1)::INT) AS b FROM '{panel.as_posix()}'
                                JOIN pf USING (kredi_id) WHERE ay > DATE '{snap:%Y-%m-%d}'
                                AND ay <= DATE '{snap + pd.DateOffset(months=24):%Y-%m-%d}' GROUP BY 1 ORDER BY 1""").df()
            con.unregister("pf")
            raw = realized_curve(pf, "raw", snap)
            print(f"{g} {name}: {len(pf):,} kredi | kredi-ay tablosuyla en buyuk risk farki "
                  f"{(raw['at_risk'].to_numpy() - check['n'].to_numpy()).__abs__().max():.0f}, "
                  f"batma farki {(raw['defaults'].to_numpy() - check['b'].to_numpy()).__abs__().max():.0f}", flush=True)
            for d in (DEFINITIONS if name == "covid" else ["raw"]):
                curves.append(realized_curve(pf, d, snap).reset_index().assign(group=g, portfolio=name, definition=d))
            if name == "covid":
                statuses += [{"group": g, **default_status(pf, snap, h)} for h in HORIZONS]
        panel.unlink()
    cp.FULL.mkdir(parents=True, exist_ok=True)
    curves = pd.concat(curves, ignore_index=True)
    curves.to_csv(cp.FULL / "realized_curves.csv", index=False)
    statuses = pd.DataFrame(statuses)
    statuses.round(6).to_csv(cp.FULL / "default_status_at_event.csv", index=False)
    after = outcome_table(con)
    after.round(3).to_csv(cp.FULL / "outcome_after_90plus.csv", index=False)
    show = curves[curves["month"].isin(HORIZONS)]
    print((100 * show.pivot_table(index=["group", "portfolio", "definition"], columns="month",
                                  values=["batma", "erken"], sort=False)).round(2).to_string())
    print(statuses.round(2).T.to_string())
    print(after.round(1).to_string(index=False))


if __name__ == "__main__":
    main()
