"""stres.portfoy_yukle: ayni tohum -> ayni krediler (2026-11-28 ORDER BY dersi)."""
import numpy as np
import pandas as pd
import pytest

import stres
from features import ISARET, KATEGORIK, OZELLIKLER, SAYISAL

N = 40
KREDILER = [f"K{i:02d}" for i in range(N)]
HESAPLANAN = {"yas", "issizlik_eyalet", "faiz_farki", "guncel_ltv", "issizlik_degisim"}


@pytest.fixture
def portfoy_dosyalari(veri_dizini):
    def yaz(kredi_sirasi=KREDILER):
        ids = list(kredi_sirasi)
        kredi = {"kredi_id": ids, "ceyrek": "2007Q1"}
        kredi.update({c: 80.0 for c in SAYISAL if c not in HESAPLANAN})
        kredi.update({c: 0 for c in ISARET})
        kredi.update({c: "X" for c in KATEGORIK})
        kredi.update(property_state="CA", original_interest_rate=6.5)
        pd.DataFrame(kredi).to_parquet(veri_dizini / "tum_krediler.parquet", index=False)
        ilk, simdi = pd.Timestamp("2008-01-01").date(), pd.Timestamp("2010-01-01").date()
        pd.DataFrame({"kredi_id": ids, "ay": simdi, "yas": 24, "y": 0}).to_parquet(
            veri_dizini / "kredi_ay.parquet", index=False)
        pd.DataFrame({"ay": [ilk, simdi], "property_state": "CA", "issizlik_eyalet": [5.0, 12.0],
                      "hpi_eyalet": [200.0, 160.0], "faiz_30y": [6.0, 5.0],
                      "issizlik_abd": [5.0, 10.0]}).to_parquet(veri_dizini / "makro.parquet", index=False)
    return yaz


def test_ayni_tohum_iki_cagrida_ayni_krediler(portfoy_dosyalari):
    portfoy_dosyalari()
    a, b = (stres.portfoy_yukle(orneklem=10, tohum=42) for _ in range(2))
    assert a["kredi_id"].nunique() == 10
    pd.testing.assert_frame_equal(a, b)


def test_orneklem_dosyadaki_satir_sirasina_bagli_degil(portfoy_dosyalari):
    """Kucuk veride DuckDB sirayi tesadufen koruyabilir; o yuzden satirlar bilerek karistirilir
    (portfoy_yukle'deki ORDER BY silinirse bu test duser)."""
    portfoy_dosyalari()
    a = stres.portfoy_yukle(orneklem=10, tohum=42)
    portfoy_dosyalari(np.random.default_rng(0).permutation(KREDILER))
    b = stres.portfoy_yukle(orneklem=10, tohum=42)
    assert a["kredi_id"].tolist() == b["kredi_id"].tolist()


def test_farkli_tohum_farkli_krediler(portfoy_dosyalari):
    portfoy_dosyalari()
    a, b = (stres.portfoy_yukle(orneklem=10, tohum=t) for t in (1, 2))
    assert set(a["kredi_id"]) != set(b["kredi_id"])


def test_portfoy_makro_ozellikleri_elle_hesapla_ayni(portfoy_dosyalari):
    portfoy_dosyalari()
    pf = stres.portfoy_yukle()
    assert len(pf) == N and list(pf.columns) == ["kredi_id", "ceyrek"] + OZELLIKLER
    s = pf.iloc[0]
    # LTV 80 * 200/160 = 100; faiz 6,5 - 5,0; issizlik 12 - 5
    assert (s["guncel_ltv"], s["faiz_farki"], s["issizlik_eyalet"], s["issizlik_degisim"]) == (100.0, 1.5, 12.0, 7.0)


def test_test_kusaklari_portfoye_alinmaz():
    with pytest.raises(ValueError, match="test kusaklari"):
        stres.portfoy_yukle(son_yil=2010)
