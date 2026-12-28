"""Kredi degerlendirme is mantigi (HTTP'den habersiz). Model ve veritabani disaridan verilir."""
import math

import numpy as np
import pandas as pd

from api.domain import kredi as k
from api.integration.db.repository import DagilimDeposu, MakroDeposu

# Salt okunur, degismeyen veri: surec basina bir kez okunur.
_ONBELLEK: dict = {}


class ModelYuklenmedi(Exception):
    """models/ altinda model yok (or. test ortami); 503 doner."""


class GecersizGirdi(ValueError):
    """Semayi gecen ama veriye gore gecersiz girdi (or. makro verisi olmayan ay); 422 doner."""


def _makro(depo: MakroDeposu) -> pd.DataFrame:
    if "makro" not in _ONBELLEK:
        _ONBELLEK["makro"] = depo.tablo()
    return _ONBELLEK["makro"]


def _dagilim(depo: DagilimDeposu):
    if "dagilim" not in _ONBELLEK:
        _ONBELLEK["dagilim"] = (depo.araliklar(), depo.kombinasyonlar())
    return _ONBELLEK["dagilim"]


def _deger_metni(ozellik: str, v) -> str:
    if ozellik in ("dti_eksik", "skor_eksik", "ortak_borclu_var", "ortak_skor_eksik", "mi_eksik"):
        return "evet" if int(v) == 1 else "hayır"
    if isinstance(v, (int, float, np.integer, np.floating)):
        if pd.isna(v):
            return "boş"
        return f"{float(v):,.2f}".rstrip("0").rstrip(".").replace(",", " ")
    kod = str(v)
    alan = next((a for a, s in k.KATEGORI_SUTUNU.items() if s == ozellik), None)
    ad = k.KODLAR.get(alan, {}).get(kod) if alan else None
    return f"{kod} ({ad})" if ad else kod


class DegerlendirmeServisi:
    def __init__(self, model, makro_depo: MakroDeposu, dagilim_depo: DagilimDeposu):
        self.model, self.makro_depo, self.dagilim_depo = model, makro_depo, dagilim_depo

    def makro_aylari(self) -> tuple[str, str]:
        aylar = _makro(self.makro_depo)["ay"]
        return aylar.min().strftime("%Y-%m"), aylar.max().strftime("%Y-%m")

    def araliklar(self):
        return _dagilim(self.dagilim_depo)[0]

    def kombinasyonlar(self) -> list[tuple[str, str, str]]:
        """Egitimde >= 30 kredide gorulen (konut tipi, oturma durumu, kredi amaci) kodlari, sirali."""
        return sorted(_dagilim(self.dagilim_depo)[1])

    def degerlendir(self, g: dict) -> dict:
        if self.model is None:
            raise ModelYuklenmedi("model yüklenmedi (models/ klasörü bulunamadı)")
        makro = _makro(self.makro_depo)
        ilk, son = self.makro_aylari()
        if not ilk <= g["degerlendirme_ay"] <= son:
            raise GecersizGirdi(f"degerlendirme_ay {ilk} ile {son} arasında olmalı (makro verisi)")
        T = pd.Timestamp(g["degerlendirme_ay"] + "-01")

        # Ozellikler: yeni kredi, baslangic = degerlendirme ayi (yas 0)
        ozl = self.model.ozellikler(pd.DataFrame([k.ham_alanlar(g)]), makro, T, T)
        soklar = {"issizlik_artis": g["issizlik_artis"], "ev_fiyati_degisim": g["ev_fiyati_degisim"] / 100,
                  "faiz_degisim": g["faiz_degisim"]}
        c = self.model.tahmin(ozl, k.UFUK, soklar, k.GECIS, k.ACIKLAMA_AYI)

        # Yarisan risk zinciri: S(t) = prod(1 - q_batma - q_erken), CIF_k(t) = sum S(t-1) q_k(t)
        q = c.q[:, 0, :]
        S, cif1, cif2, egri = 1.0, 0.0, 0.0, []
        for t in range(k.UFUK):
            cif1 += S * q[t, 1]
            cif2 += S * q[t, 2]
            S *= q[t, 0]
            egri.append({"ay": t + 1, "batma": cif1, "erken": cif2, "acik": S,
                         "aylik_batma": float(q[t, 1]), "aylik_erken": float(q[t, 2])})
        ozet = [{"ay": a, "batma": egri[a - 1]["batma"], "erken": egri[a - 1]["erken"]} for a in k.OZET_AYLARI]

        katki = c.katki.iloc[0]
        ilk_n = katki.abs().sort_values(ascending=False).index[: k.EN_ETKILI]
        etkenler = [{"ozellik": o, "ad": k.OZELLIK_ADI.get(o, o),
                     "deger": _deger_metni(o, c.aciklama_ozellikleri.iloc[0][o]), "katki": float(katki[o])}
                    for o in ilk_n]
        assert all(math.isfinite(e["batma"]) for e in egri)

        araliklar, kombinasyonlar = _dagilim(self.dagilim_depo)
        return {
            "ozet": ozet,
            "egri": egri,
            "aciklama": {"ay": k.ACIKLAMA_AYI, "birim": k.ACIKLAMA_BIRIMI, "taban": float(c.taban[0]),
                         "etkenler": etkenler},
            "uyarilar": k.uyarilar(g, araliklar, kombinasyonlar),
            "varsayimlar": {"degerlendirme_ay": g["degerlendirme_ay"], "issizlik_artis": g["issizlik_artis"],
                            "ev_fiyati_degisim": g["ev_fiyati_degisim"], "faiz_degisim": g["faiz_degisim"],
                            "gecis_ay": k.GECIS, "ufuk_ay": k.UFUK,
                            "makro": "değerlendirme ayının seviyesinde sabit + şoklar"},
            "not": k.PROTOTIP_NOTU,
        }
