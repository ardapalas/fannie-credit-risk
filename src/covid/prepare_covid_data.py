"""COVID deneyi icin ceyrek dosyalarini hazirlar (test sonrasi, kesif amacli).

Kullanim (proje kokunden):
    python src/covid/prepare_covid_data.py                 # iki grubun tamami, kaldigi yerden devam eder
    python src/covid/prepare_covid_data.py 2019Q1 2005Q1   # secilen ceyrekler

Ornekleme (%5 hash), batma tanimi ve baslangic ozellikleri src/data/prepare_data.py'den IMPORT edilir.
Farklar: gozlem 2022-12'ye kadar gider; erteleme sutunlari ham parquet'te durur (ham_parquet SELECT * yazar).
2013-2019: zip -> gecici CSV -> orneklem parquet -> CSV silinir. ZIP'LER SILINMEZ. Ceyrekler tek tek islenir.
2005-2012: data/processed/*_raw.parquet salt okunur kullanilir.
"""
import shutil
import sys
import time
import zipfile

import duckdb

import covid_paths as cp
import prepare_data

SAMPLE_RATE = 0.05
DISK_MARGIN = 20 * 10**9     # acilan CSV'den sonra diskte kalmasi gereken bos alan


def extract_csv(quarter):
    """Zip'teki <ceyrek>.csv'yi gecici klasore acar (CRC'yi zipfile dogrular)."""
    target = cp.COVID_TMP / f"{quarter}.csv"
    with zipfile.ZipFile(cp.RAW_ZIPS / f"{quarter}.zip") as z:
        info = z.getinfo(f"{quarter}.csv")
        if shutil.disk_usage(cp.COVID_TMP).free < info.file_size + DISK_MARGIN:
            raise RuntimeError(f"{quarter}: yeterli bos disk yok ({info.file_size / 1e9:.1f} GB acilacak)")
        with z.open(info) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst, 16 * 1024 * 1024)
    if target.stat().st_size != info.file_size:
        raise RuntimeError(f"{quarter}: acilan dosya boyutu zip kaydiyla uyusmuyor")
    return target


def sample_raw(con, quarter):
    """Zip -> orneklenmis ham parquet. Once gecici ada yazilir: yarim dosya tamamlanmis gorunmez."""
    final = cp.raw_path(quarter)
    if final.exists():
        return final
    csv = extract_csv(quarter)
    try:
        with cp.redirected(prepare_data, HAM=cp.COVID_TMP, ISLENMIS=cp.COVID_TMP):
            tmp = prepare_data.ham_parquet(con, quarter, SAMPLE_RATE)
        if con.sql(f"SELECT COUNT(*) FROM '{tmp.as_posix()}'").fetchone()[0] == 0:
            raise RuntimeError(f"{quarter}: orneklem bos")
        tmp.replace(final)
    finally:
        csv.unlink(missing_ok=True)
    return final


def loan_table(con, quarter, observation_end=cp.OBSERVATION_END):
    """Kredi basina sonuc (HAM batma tanimi, yeni gozlem sonu) + baslangic ozellikleri."""
    p = cp.raw_path(quarter).as_posix()
    with cp.redirected(prepare_data, KESIM=observation_end):
        d = prepare_data.sonuclar(con, p)
    d = d.merge(prepare_data.baslangic(con, p), on="kredi_id", how="left")
    d = prepare_data.eksikleri_isle(d)
    d.insert(1, "ceyrek", quarter)
    return d.sort_values("kredi_id", ignore_index=True)


def prepare_quarter(con, quarter):
    """Tek ceyrek; tamamlanmissa False doner."""
    target = cp.COVID_LOANS / f"{quarter}_loans.parquet"
    if target.exists() and cp.raw_path(quarter).exists():
        return False
    sample_raw(con, quarter)
    tmp = cp.COVID_TMP / target.name
    loan_table(con, quarter).to_parquet(tmp, index=False)
    tmp.replace(target)
    return True


def main():
    for d in (cp.COVID_RAW, cp.COVID_LOANS, cp.COVID_TMP):
        d.mkdir(parents=True, exist_ok=True)
    wanted = sys.argv[1:] or [q for g in cp.GROUPS for q in cp.quarters(g)]
    con = duckdb.connect()
    con.execute("SET memory_limit='6GB'")
    for q in wanted:
        t = time.time()
        done = prepare_quarter(con, q)
        n = con.sql(f"SELECT COUNT(*) FROM '{(cp.COVID_LOANS / f'{q}_loans.parquet').as_posix()}'").fetchone()[0]
        print(f"{q}: {n:,} kredi | {'islendi' if done else 'zaten vardi'} | {time.time() - t:.0f} sn", flush=True)


if __name__ == "__main__":
    main()
