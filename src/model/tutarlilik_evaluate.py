"""Tutarlilik kontrolu: POST /loans/evaluate'in kod yolu == stres.senaryo_calistir.

Kullanim (proje kok dizininden; veritabaninda makro_aylik dolu olmali):
    python src/model/tutarlilik_evaluate.py [kredi_sayisi]

Stres portfoyunden (Ocak 2010, 20 bin kredilik sabit tohumlu orneklemin ilk N'i) krediler alinir:
  1) Ham alanlar tum_krediler'deki turetilmis alanlardan geri kurulur (ortak borclu skoru tabloda yok:
     skor_min < borclu skoru ise ortak skor = skor_min, degilse borclu skoru -> turetilmis ozellikler ayni).
  2) Endpoint'in yolu: KrediModeli.ozellikler (eksikleri_isle + makro_ozellikleri, makro VERITABANINDAN)
     ve KrediModeli.tahmin (60 ay tek seferde). Baslangic ayi = Ocak 2010 - yas.
  3) stres.senaryo_calistir her kredi icin ayri calistirilir; birikimli egriden aylik olasiliklar cikarilir.
  Ozellikler ve aylik olasiliklar karsilastirilir (baz ve siddetli senaryo).
CIKTI SADECE EKRANA basilir (kredi bazinda veri icerir; commit edilmez, dosyaya yazilmaz).
"""
import sys
import time
from pathlib import Path

KOK = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(KOK), str(KOK / "src" / "model"), str(KOK / "src" / "data")]

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import stres  # noqa: E402
from api.integration.db.repository import MakroDeposu  # noqa: E402
from api.integration.db.session import OturumYap, motor  # noqa: E402
from api.integration.model.kredi_modeli import KrediModeli  # noqa: E402
from features import KATEGORIK, OZELLIKLER  # noqa: E402

T = pd.Timestamp("2010-01-01")
UFUK = 36


def ham_geri_kur(pf: pd.DataFrame) -> pd.DataFrame:
    """tum_krediler'deki turetilmis alanlardan eksikleri_isle'nin girdisi olan ham alanlar."""
    b = pf["borrower_credit_score_at_origination"].astype(float)
    ham = pf[[c for c in OZELLIKLER if c in (
        "original_interest_rate", "original_upb", "original_loan_term", "original_loan_to_value_ratio_ltv",
        "original_combined_loan_to_value_ratio_cltv", "number_of_borrowers", "channel",
        "first_time_home_buyer_indicator", "loan_purpose", "property_type", "occupancy_status",
        "property_state")]].copy()
    ham["borrower_credit_score_at_origination"] = b.where(pf["skor_eksik"] == 0)
    ortak = np.where(pf["ortak_borclu_var"] == 0, np.nan,
                     np.where(pf["ortak_skor_eksik"] == 1, np.nan,
                              np.where(pf["skor_eksik"] == 1, pf["skor_min"],
                                       np.minimum(pf["skor_min"], b))))
    ham["co_borrower_credit_score_at_origination"] = ortak
    ham["debt_to_income_dti"] = pf["debt_to_income_dti"].where(pf["dti_eksik"] == 0)
    ham["mortgage_insurance_percentage"] = pf["mortgage_insurance_percentage"].where(pf["mi_eksik"] == 0)
    ham["mortgage_insurance_type"] = pf["mortgage_insurance_type"].astype(str).replace("yok", None)
    return ham


def aylik_olasilik(egri: pd.DataFrame) -> np.ndarray:
    """senaryo_calistir'in birikimli egrisinden (tek kredi) aylik q_batma, q_erken."""
    acik_once = np.concatenate([[1.0], egri["acik"].to_numpy()[:-1]])
    return np.column_stack([np.diff(egri["batma"].to_numpy(), prepend=0) / acik_once,
                            np.diff(egri["erken"].to_numpy(), prepend=0) / acik_once])


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    pf = stres.portfoy_yukle("2010-01-01", 2005, 2009, orneklem=20_000, tohum=42).head(n).reset_index(drop=True)
    m = stres.model_yukle()
    km = KrediModeli(KOK / "models")
    with OturumYap() as o:
        makro = MakroDeposu(o).tablo()
    print(f"veritabani: {motor.dialect.name} | makro_aylik {len(makro):,} satir | {n} kredi | ufuk {UFUK} ay")

    # 1) Ozellikler: endpoint yolu (Python + makro DB) vs stres portfoyu (SQL)
    baslangic = pd.Series([T - pd.DateOffset(months=int(y)) for y in pf["yas"]])
    ozl = km.ozellikler(ham_geri_kur(pf), makro, baslangic, T)
    sayisal = [c for c in OZELLIKLER if c not in KATEGORIK]
    fark = (ozl[sayisal].astype(float) - pf[sayisal].astype(float)).abs().max()
    kat_ayni = all((ozl[c].astype(str) == pf[c].astype(str)).all() for c in KATEGORIK)
    print(f"\n1) ozellikler: en buyuk sayisal fark {fark.max():.1e} ({fark.idxmax()}) | kategorikler ayni: {kat_ayni}")

    # 2) Aylik olasiliklar: endpoint (60 ay tek tahmin) vs senaryo_calistir (kredi kredi, ay ay)
    for ad, p in {"baz": stres.SENARYOLAR["Baz"], "siddetli": stres.SENARYOLAR["Siddetli"]}.items():
        soklar = {"issizlik_artis": p["issizlik_artis"], "ev_fiyati_degisim": p["ev_fiyati_degisim"],
                  "faiz_degisim": p["faiz_degisim"]}
        t0 = time.time()
        cikti = km.tahmin(ozl, UFUK, soklar, gecis_ay=12, aciklama_ayi=24)
        sure = time.time() - t0
        q_end = cikti.q[:, :, 1:]                                  # (ufuk, n, 2)
        q_str = np.stack([aylik_olasilik(stres.senaryo_calistir(pf.iloc[[i]], m, **p))
                          for i in range(n)], axis=1)            # (ufuk, n, 2)
        fark = np.abs(q_end - q_str)
        goreli = fark / np.maximum(q_str, 1e-12)
        print(f"2) {ad:8s}: aylik q en buyuk mutlak fark {fark.max():.1e} | en buyuk goreli fark {goreli.max():.1e}"
              f" | birebir ayni oran: {(fark == 0).mean():.1%} | endpoint tahmin suresi {sure * 1000:.0f} ms"
              f" | ort. aylik q_batma {q_end[:, :, 0].mean():.5f}")


if __name__ == "__main__":
    main()
