"""Dondurulmus kalibre LightGBM sarmalayicisi (POST /loans/evaluate).

Modeller SADECE okunur (models/lgbm.joblib, models/kalibrasyon.joblib); uygulama acilisinda bir kez
yuklenir. Ozellik ve senaryo kodu KOPYALANMAZ, mevcut fonksiyonlar dogrudan kullanilir:
  prepare_data.eksikleri_isle   -> skor_min, eksiklik isaretleri, CLTV/MI mantiksal doldurmalari
  stres.makro_ozellikleri       -> yas, faiz_farki, guncel_ltv, issizlik (build_dataset SQL'inin karsiligi)
  stres.ay_ozellikleri          -> t. ayin ozellikleri (soklar gecis_ay boyunca dogrusal)
  model_lgbm.hazirla, kalibrasyon.uygula
Tutarlilik: src/model/tutarlilik_evaluate.py bu kod yolunu stres.senaryo_calistir ile karsilastirir.
"""
import sys
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from api.config import KOK

for _yol in (KOK / "src" / "model", KOK / "src" / "data"):
    if str(_yol) not in sys.path:
        sys.path.insert(0, str(_yol))

from features import KATEGORIK, OZELLIKLER  # noqa: E402
from kalibrasyon import uygula  # noqa: E402
from model_lgbm import hazirla  # noqa: E402
from prepare_data import eksikleri_isle  # noqa: E402
from stres import ay_ozellikleri, makro_ozellikleri  # noqa: E402

BATMA = 1


@dataclass
class ModelCiktisi:
    q: np.ndarray                  # (ufuk, n, 3) kalibre aylik olasiliklar: devam, batma, erken
    katki: pd.DataFrame            # (n, ozellik) batma sinifi HAM skor katkilari, aciklama ayinda
    taban: np.ndarray              # (n,) katki tabani (beklenen ham skor)
    aciklama_ozellikleri: pd.DataFrame  # (n, ozellik) aciklama ayindaki ozellik degerleri


class KrediModeli:
    def __init__(self, model_dizini: Path):
        lg = joblib.load(Path(model_dizini) / "lgbm.joblib")
        self.model = lg["model"]
        self.kategoriler: dict[str, list] = lg["kategoriler"]
        self.kalibrasyon = joblib.load(Path(model_dizini) / "kalibrasyon.joblib")["LightGBM"]

    def ozellikler(self, ham: pd.DataFrame, makro: pd.DataFrame, baslangic_ay, degerlendirme_ay) -> pd.DataFrame:
        """Ham kredi alanlari (prepare_data'daki adlarla, co_borrower skoru dahil) -> model ozellikleri."""
        d = ham.copy()
        # Sayisal ham alanlar float: tamami bos (None) bir sutun object tipinde kalir ve skor_min gibi
        # turetilmis ozellikler LightGBM'in reddettigi object tipine doner. Degerler degismez.
        for c in d.columns:
            if c not in KATEGORIK and c != "mortgage_insurance_type":
                d[c] = pd.to_numeric(d[c], errors="raise").astype(float)
        d = eksikleri_isle(d)
        for c, v in makro_ozellikleri(d, makro, baslangic_ay, degerlendirme_ay).items():
            d[c] = v
        return d[OZELLIKLER]

    def tahmin(self, ozl: pd.DataFrame, ufuk: int, soklar: dict, gecis_ay: int, aciklama_ayi: int) -> ModelCiktisi:
        """ufuk ay boyunca kalibre aylik olasiliklar + aciklama ayinda batma katkilari (pred_contrib)."""
        n = len(ozl)
        X0 = hazirla(ozl, self.kategoriler)
        # Tum aylar tek tabloda (ay ay arka arkaya: satir = (t-1)*n + i) ve tek vektor islemiyle:
        # ay_ozellikleri t dizisini kabul eder; ay ay kopyalayip birlestirmekten ~10 kat hizli.
        tekrar = X0.iloc[np.tile(np.arange(n), ufuk)].reset_index(drop=True)
        t = np.repeat(np.arange(1, ufuk + 1), n)
        X = ay_ozellikleri(tekrar, t, gecis_ay=gecis_ay, **soklar)
        q = uygula(self.model.predict_proba(X), self.kalibrasyon).reshape(ufuk, n, 3)

        Xa = X.iloc[(aciklama_ayi - 1) * n: aciklama_ayi * n].reset_index(drop=True)
        F = len(OZELLIKLER)
        # Kucuk tahminde tek cekirdek daha hizli (cok cekirdegin is parcacigi yuku buyuk)
        k = self.model.booster_.predict(Xa, pred_contrib=True, num_threads=1).reshape(n, 3, F + 1)[:, BATMA, :]
        katki = pd.DataFrame(k[:, :F], columns=OZELLIKLER)
        return ModelCiktisi(q=q, katki=katki, taban=k[:, F], aciklama_ozellikleri=Xa)

    def kategori_kodlari(self) -> dict[str, list[str]]:
        return {c: [str(v) for v in self.kategoriler[c]] for c in KATEGORIK}
