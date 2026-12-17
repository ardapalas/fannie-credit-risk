"""Yarisan riskler zinciri: her ay batma %1, erken %2 -> elle hesaplanabilen birikimli egri."""
import numpy as np
import pandas as pd
import pytest

import stres
from features import ISARET, KATEGORIK, SAYISAL
from vintage import MAKS_YAS, birikimli

# S = 1; 0,97; 0,9409 -> batma 0,01 * (1 + 0,97 + 0,9409)
BATMA = [0.0100, 0.0197, 0.029109]
ERKEN = [0.0200, 0.0394, 0.058218]
Q = [0.97, 0.01, 0.02]


def test_tahmin_egrisi():
    e = birikimli(np.array([1, 2, 3]), np.zeros(3), np.ones(3), np.tile(Q, (3, 1)))
    np.testing.assert_allclose(e[1], BATMA)
    np.testing.assert_allclose(e[2], ERKEN)


def test_gercek_egri_agirlikli_paylardan():
    # her yasta agirliklar: devam 97, batti 1, erken 2
    e = birikimli(np.repeat([1, 2, 3], 3), np.tile([0, 1, 2], 3), np.tile([97.0, 1.0, 2.0], 3))
    np.testing.assert_allclose(e[1], BATMA)
    np.testing.assert_allclose(e[2], ERKEN)


def test_satir_sirasi_sonucu_degistirmez():
    yas, y, w = np.repeat([1, 2, 3], 3), np.tile([0, 1, 2], 3), np.tile([97.0, 1.0, 2.0], 3)
    s = [8, 0, 5, 2, 7, 1, 4, 6, 3]
    pd.testing.assert_frame_equal(birikimli(yas, y, w), birikimli(yas[s], y[s], w[s]))


def test_batan_ve_erken_kapatan_toplami_1_eksi_hayatta_kalan():
    t = np.arange(1, 61)
    e = birikimli(t, np.zeros(60), np.ones(60), np.tile(Q, (60, 1)))
    np.testing.assert_allclose(e[1] + e[2], 1 - 0.97 ** t)


def test_maksimum_yastan_sonrasi_egride_yok():
    e = birikimli(np.array([MAKS_YAS, MAKS_YAS + 1]), np.zeros(2), np.ones(2), np.tile(Q, (2, 1)))
    assert e.index.tolist() == [MAKS_YAS]


def test_stres_zinciri_ayni_sonucu_verir():
    """senaryo_calistir kredi basina ayni zinciri kurar (sabit olasilik veren sahte model)."""
    class SahteModel:
        def predict_proba(self, X):
            return np.tile(Q, (len(X), 1))

    pf = pd.DataFrame({**{c: [1.0, 2.0] for c in SAYISAL}, **{c: [0, 0] for c in ISARET},
                       **{c: ["X", "X"] for c in KATEGORIK}})
    m = {"model": SahteModel(), "kategoriler": {c: ["X"] for c in KATEGORIK},
         "kalibrasyon": {1: (1.0, 0.0), 2: (1.0, 0.0)}}
    e = stres.senaryo_calistir(pf, m, ufuk=3)
    np.testing.assert_allclose(e["batma"], BATMA)
    np.testing.assert_allclose(e["erken"], ERKEN)
    assert e["acik"].iloc[-1] == pytest.approx(0.97 ** 3)
