"""model-v2 egitim seti: 2005-2016 egitim, 2017 dogrulama; gozlem kesimi 2020-02-01 (model-v1 ile ayni).

Kullanim (proje kokunden):
    python src/covid/v2/build_v2_dataset.py            # ~6 dk
    python src/covid/v2/build_v2_dataset.py --check    # 2005-2012 satirlari mevcut egitim_seti ile ayni mi

Butun kusaklarin aylik kayitlari ONCE kesilir (kesimden sonraki aylar ve erteleme alanlari yazilmaz), sonra prepare_data ve
build_dataset'in mevcut fonksiyonlari bu kesilmis dosyalar uzerinde calisir. data/covid/loans kullanilmaz: oradaki sonuclar
2022'ye kadar gidiyor. 2018-2019 dosyalari hic acilmaz.

2005-2012 de hazir egitim_seti'nden ALINMAZ: build_dataset kredinin baslangic ayini butun kayitlardan bulur ve birkac kredide
kesimden SONRAKI bir loan_age kaydi yasi 1 ay degistirmis. --check farkin yalniz bundan geldigini dogrular.

Cikti (git disi): data/covid/v2/raw/*.parquet, data/covid/v2/training_set.parquet
"""
import shutil
import sys

import duckdb
import pandas as pd

import v2_paths as vp
import covid_paths as cp
import build_dataset
import prepare_data
from covid_data_summary import MONTH


def truncate_raw(con, source, target):
    """Aylik kayitlari kesimde keser, erteleme alanlarini atar."""
    present = [c for c in vp.ASSISTANCE if c in con.sql(f"SELECT * FROM '{source.as_posix()}' LIMIT 0").columns]
    drop = f"EXCLUDE ({', '.join(present)})" if present else ""
    tmp = target.with_suffix(".tmp")
    con.execute(f"""COPY (SELECT * {drop} FROM '{source.as_posix()}' WHERE {MONTH} <= DATE '{vp.CUTOFF:%Y-%m-%d}')
                    TO '{tmp.as_posix()}' (FORMAT parquet)""")
    tmp.replace(target)


def loan_table(con, raw, quarter):
    """prepare_data.hazirla ile ayni adimlar (CSV okuma haric), kesilmis dosyadan."""
    p = raw.as_posix()
    with cp.redirected(prepare_data, KESIM=vp.CUTOFF):
        d = prepare_data.sonuclar(con, p)
    d = prepare_data.eksikleri_isle(d.merge(prepare_data.baslangic(con, p), on="kredi_id", how="left"))
    d.insert(1, "ceyrek", quarter)
    return d.sort_values("kredi_id", ignore_index=True)


def sampled_rows(con, quarters, raw_dir, work, source=cp.raw_path):
    """Kesme -> kredi tablosu -> kredi-ay -> orneklenmis satirlar + makro. Mevcut fonksiyonlar, yonlendirilmis yollar."""
    for d in (raw_dir, work):
        d.mkdir(parents=True, exist_ok=True)
    loans = []
    for q in quarters:
        raw = raw_dir / f"{q}_raw.parquet"
        truncate_raw(con, source(q), raw)
        loans.append(loan_table(con, raw, q))
        print(f"{q}: {len(loans[-1]):,} kredi, {loans[-1]['olay'].value_counts().to_dict()}", flush=True)
    pd.concat(loans, ignore_index=True).to_parquet(work / "loans.parquet", index=False)
    with cp.redirected(build_dataset, RAW=(raw_dir / "*_raw.parquet").as_posix(), KREDI=(work / "loans.parquet").as_posix(),
                       KREDI_AY=(work / "loan_months.parquet").as_posix(), EGITIM=(work / "sampled.parquet").as_posix()):
        build_dataset.kredi_ay_olustur(con)
        build_dataset.egitim_seti_olustur(con)
    return work / "sampled.parquet"


def finalize(con, sampled, target):
    """bolum ceyrekten yeniden yazilir (build_dataset'teki 2008/2009 siniri sabit).
    Sira sabitlenir: LightGBM'in satir orneklemesi ve %10 ayirma siraya bagli."""
    columns = ", ".join(c for c in con.sql(f"SELECT * FROM '{sampled.as_posix()}' LIMIT 0").columns if c != "bolum")
    tmp = target.with_suffix(".tmp")
    con.execute(f"""
        COPY (SELECT {columns}, CASE WHEN left(ceyrek, 4)::INT <= {max(vp.TRAIN_YEARS)} THEN 'egitim' ELSE 'dogrulama' END AS bolum
              FROM '{sampled.as_posix()}'
              ORDER BY kredi_id, ay) TO '{tmp.as_posix()}' (FORMAT parquet)""")
    tmp.replace(target)


def verify(con, path):
    """Sizinti kontrolleri; biri bozulursa hata."""
    t = f"'{path.as_posix()}'"
    columns = con.sql(f"SELECT * FROM {t} LIMIT 0").columns
    assert not set(columns) & (set(vp.ASSISTANCE) | set(prepare_data.SONUC) - {"kredi_id", "ceyrek"}), "yasak sutun"
    last, first_year, last_year, dup, future = con.sql(f"""
        SELECT MAX(ay)::DATE, MIN(left(ceyrek, 4))::INT, MAX(left(ceyrek, 4))::INT,
               COUNT(*) - COUNT(DISTINCT (kredi_id, ay)), SUM((y > 0 AND ay > DATE '{vp.CUTOFF:%Y-%m-%d}')::INT) FROM {t}""").fetchone()
    assert pd.Timestamp(last) <= vp.CUTOFF and future == 0, f"kesim sonrasi ay: {last}"
    assert first_year >= min(vp.TRAIN_YEARS) and last_year <= vp.VALID_YEAR, "beklenmeyen kusak"
    assert dup == 0, "tekrarlanan kredi-ay"
    wrong = con.sql(f"""SELECT COUNT(*) FROM {t} WHERE (bolum = 'egitim') <> (left(ceyrek, 4)::INT <= {max(vp.TRAIN_YEARS)})
                        OR agirlik <> CASE WHEN y = 0 THEN {build_dataset.AGIRLIK} ELSE 1 END""").fetchone()[0]
    assert wrong == 0, "bolum ya da agirlik hatali"
    return {"last_month": str(last), "first_cohort": first_year, "last_cohort": last_year}


def summary(con, path):
    t = f"'{path.as_posix()}'"
    print(con.sql(f"""SELECT bolum, y, COUNT(*) AS rows, COUNT(DISTINCT kredi_id) AS loans, SUM(agirlik) AS represented,
                             MIN(ay) AS first_month, MAX(ay) AS last_month FROM {t} GROUP BY ALL ORDER BY bolum DESC, y""").df().to_string(index=False))
    # build_dataset.ozet'teki sizinti tablosu, yeni kusaklar ayri: oranlar y degerleri arasinda benzer olmali
    print(con.sql(f"""SELECT left(ceyrek, 4)::INT >= {max(vp.OLD_YEARS) + 1} AS new_cohorts, y, AVG((yas IS NULL)::INT) AS yas_bos,
                             AVG((yas < 0)::INT) AS yas_negatif, ROUND(AVG((issizlik_degisim = 0)::INT), 3) AS issizlik_degisim_sifir,
                             ROUND(AVG((guncel_ltv = original_loan_to_value_ratio_ltv)::INT), 3) AS guncel_ltv_ayni,
                             ROUND(AVG((guncel_ltv IS NULL)::INT), 4) AS guncel_ltv_bos, ROUND(AVG((faiz_farki IS NULL)::INT), 4) AS faiz_farki_bos
                      FROM {t} GROUP BY ALL ORDER BY 1, 2""").df().to_string(index=False))


def connect():
    con = duckdb.connect()
    con.execute(f"SET memory_limit='6GB'; SET temp_directory='{(vp.DATA / 'duck').as_posix()}'")
    return con


def check(con):
    """2005-2012: mevcut egitim_seti ile ayni satirlar. Fark yalniz baslangic ayi kesimden sonraki kayitla degisen kredilerde
    ve yalniz yasa bagli sutunlarda olabilir."""
    key, last = ["kredi_id", "ay"], max(vp.OLD_YEARS)
    old = f"(SELECT * FROM '{(cp.PROCESSED / 'egitim_seti.parquet').as_posix()}')"
    new = f"(SELECT * FROM '{vp.TRAINING_SET.as_posix()}' WHERE left(ceyrek, 4)::INT <= {last})"
    columns = [c for c in con.sql(f"SELECT * FROM {old} LIMIT 0").columns if c not in key + ["bolum"]]
    n_old, n_new, n_both = (con.sql(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in
                            (old, new, f"{old} a JOIN {new} b USING (kredi_id, ay)"))
    differs = {c: con.sql(f"SELECT DISTINCT kredi_id FROM {old} a JOIN {new} b USING (kredi_id, ay) "
                          f"WHERE a.{c} IS DISTINCT FROM b.{c}").df()["kredi_id"] for c in columns}
    differs = {c: set(v) for c, v in differs.items() if len(v)}
    loans = set().union(*differs.values()) if differs else set()
    files = [cp.raw_path(q).as_posix() for q in vp.quarters(vp.OLD_YEARS)]
    con.register("differing", pd.DataFrame({"id": sorted(loans)}))
    start = f"MIN(({MONTH} - to_months(TRY_CAST(loan_age AS INT)))::DATE)"
    explained = con.sql(f"""SELECT loan_identifier FROM read_parquet({files}, union_by_name=true)
                            WHERE loan_identifier IN (SELECT id FROM differing) GROUP BY 1
                            HAVING {start} IS DISTINCT FROM {start} FILTER (WHERE {MONTH} <= DATE '{vp.CUTOFF:%Y-%m-%d}')""").df()
    print(f"mevcut {n_old:,} satir, yeni {n_new:,}, ortak {n_both:,} | farkli sutunlar (kredi sayisi): "
          f"{ {c: len(v) for c, v in differs.items()} } | farkli kredi {len(loans)}, kesim sonrasi kayitla aciklanan {len(explained)}")
    assert set(differs) <= {"yas", "guncel_ltv", "issizlik_degisim"} and len(explained) == len(loans)
    assert abs(n_old - n_new) + abs(n_old - n_both) <= len(loans)


def main():
    vp.DATA.mkdir(parents=True, exist_ok=True)
    con = connect()
    if "--check" in sys.argv:
        check(con)
        return
    work = vp.DATA / "work"
    finalize(con, sampled_rows(con, vp.quarters(vp.ALL_YEARS), vp.RAW, work), vp.TRAINING_SET)
    shutil.rmtree(work)
    print(verify(con, vp.TRAINING_SET))
    summary(con, vp.TRAINING_SET)


if __name__ == "__main__":
    main()
