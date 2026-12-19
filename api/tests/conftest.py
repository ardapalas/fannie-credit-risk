"""Test duzeni: bellek ici SQLite + SENTETIK toplulastirilmis veri (gercek veri kullanilmaz).
Uygulamanin oturum bagimliligi bu veritabanina, kredi modeli SAHTE modele yonlendirilir."""
import itertools
import os

# Testler HER ZAMAN SQLite + sentetik veri: .env'deki DATABASE_URL (Postgres) testlere karismasin.
# Gercek model de YUKLENMESIN (repoda yok; testler sahte modelle calisir).
# api modulleri ice aktarilmadan ONCE ayarlanmali (motor ve ayarlar ice aktarmada olusturuluyor).
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["MODEL_DIZINI"] = os.path.join(os.path.dirname(__file__), "_model_yok")
# Gercek OpenAI anahtari testlere karismasin: LLM her zaman sahte istemci (test_ask.py).
os.environ["OPENAI_API_KEY"] = ""

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from api.domain import izgara  # noqa: E402
from api.integration.db.models import (EgitimAralik, EgitimKombinasyon, EyaletOzet, KusakOzet,  # noqa: E402
                                       MakroAylik, ModelMetrik, SenaryoSonuc, Taban, VintageEgri)
from api.integration.db.session import oturum_al  # noqa: E402
from api.main import app  # noqa: E402
from api.service.bagimliliklar import kredi_modeli  # noqa: E402

EKSIK_SENARYO = (6.0, -30.0, -1.0)          # 404 testi icin bilerek yazilmayan izgara noktasi
SAHTE_Q = (0.990, 0.004, 0.006)             # sahte modelin her ay verdigi devam / batma / erken


class SahteModel:
    """Gercek KrediModeli ile ayni arayuz; sabit olasiliklar ve sabit katkilar (testler icin)."""
    KATKI = {"guncel_ltv": 0.30, "borrower_credit_score_at_origination": -0.50, "faiz_farki": 0.10,
             "property_state": 0.05, "yas": 0.20, "skor_min": -0.40, "issizlik_eyalet": 0.01,
             "loan_purpose": -0.02, "dti_eksik": 0.15, "original_upb": 0.001}

    def __init__(self):
        self.son_cagri = None

    def ozellikler(self, ham, makro, baslangic_ay, degerlendirme_ay):
        self.son_cagri = {"ham": ham, "baslangic": baslangic_ay, "degerlendirme": degerlendirme_ay}
        return ham

    def tahmin(self, ozl, ufuk, soklar, gecis_ay, aciklama_ayi):
        from api.integration.model.kredi_modeli import ModelCiktisi
        self.son_cagri.update(soklar=soklar, ufuk=ufuk, gecis=gecis_ay, aciklama=aciklama_ayi)
        q = np.tile(np.array(SAHTE_Q), (ufuk, len(ozl), 1))
        degerler = {o: [1 if o == "dti_eksik" else ("CA" if o == "property_state" else 80.0)] for o in self.KATKI}
        return ModelCiktisi(q=q, katki=pd.DataFrame([self.KATKI]), taban=np.array([-6.0]),
                            aciklama_ozellikleri=pd.DataFrame(degerler))


def sentetik_veri(o):
    for ceyrek, bolum in (("2007Q1", "egitim"), ("2009Q1", "dogrulama")):
        o.add(KusakOzet(ceyrek=ceyrek, bolum=bolum, kredi_sayisi=1000, batti_orani=0.1,
                        erken_orani=0.8, sansurlu_orani=0.1))
        for olay, seri, yas in itertools.product(("batti", "erken_kapatti"), ("gercek", "lgbm"), range(3)):
            if seri == "lgbm" and bolum == "egitim":
                continue                    # model egrisi sadece dogrulama/test kusaklarinda
            o.add(VintageEgri(ceyrek=ceyrek, olay=olay, seri=seri, yas=yas, bolum=bolum, deger=0.01 * yas))
    o.add(EyaletOzet(eyalet="CA", yil=2007, kredi_sayisi=500, batti_orani=0.2))
    o.add(EyaletOzet(eyalet="VI", yil=2007, kredi_sayisi=None, batti_orani=None))   # gizli hucre
    o.add(EyaletOzet(eyalet="CA", yil=2008, kredi_sayisi=400, batti_orani=0.15))
    for bolum in ("dogrulama", "test"):
        o.add(ModelMetrik(metrik="batma_auc", model="LightGBM", durum="sonra", bolum=bolum, deger=0.83))
    for iss, ev, faiz in itertools.product(izgara.ISSIZLIK, izgara.EV_FIYATI, izgara.FAIZ):
        if (iss, ev, faiz) == EKSIK_SENARYO:
            continue
        for ay in range(1, izgara.UFUK + 1):
            # sentetik: deger parametreleri kodlar -> hangi noktanin secildigi testten okunabilir
            o.add(SenaryoSonuc(issizlik=iss, ev_fiyati=ev, faiz=faiz, gecis=izgara.GECIS,
                               ufuk=izgara.UFUK, ay=ay, batma=0.001 * ay, erken=0.01 * ay, acik=1 - 0.011 * ay))
    # Kredi degerlendirme: sentetik makro (2006-01 .. 2020-12, iki eyalet) ve egitim dagilimi
    for ay in pd.date_range("2006-01-01", "2020-12-01", freq="MS"):
        for eyalet in ("CA", "TX"):
            o.add(MakroAylik(ay=ay.date(), eyalet=eyalet, issizlik_eyalet=5.0, hpi_eyalet=200.0,
                             faiz_30y=5.0, issizlik_abd=5.0))
    for ozellik, p01, p99 in [("borrower_credit_score_at_origination", 587, 814), ("original_interest_rate", 4.875, 7.375),
                              ("original_loan_to_value_ratio_ltv", 20, 95), ("number_of_borrowers", 1, 2)]:
        o.add(EgitimAralik(ozellik=ozellik, p01=p01, p99=p99, kredi_sayisi=1000))
    o.add(EgitimKombinasyon(konut_tipi="SF", oturma="P", amac="P", kredi_sayisi=5000))
    o.commit()


@pytest.fixture(scope="session")
def sahte_model():
    return SahteModel()


@pytest.fixture(scope="session")
def istemci(sahte_model):
    motor = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Taban.metadata.create_all(motor)
    Oturum = sessionmaker(bind=motor)
    with Oturum() as o:
        sentetik_veri(o)

    def test_oturumu():
        with Oturum() as o:
            yield o

    app.dependency_overrides[oturum_al] = test_oturumu
    app.dependency_overrides[kredi_modeli] = lambda: sahte_model
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


TIPIK_KREDI = {
    "kredi_skoru": 720, "borclu_sayisi": 1, "borc_gelir": 35, "ilk_ev": "N", "faiz": 6.0, "tutar": 200000,
    "vade": 360, "ltv": 80, "cltv": 80, "kredi_amaci": "P", "kanal": "R", "mi_yuzdesi": 0, "mi_tipi": "yok",
    "eyalet": "CA", "konut_tipi": "SF", "oturma_durumu": "P", "degerlendirme_ay": "2007-01",
}
