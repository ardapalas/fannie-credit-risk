"""kalibrasyon: Platt donusumu siralamayi korur, olasiliklar gecerli kalir, seviye duzelir."""
import numpy as np
import pytest
from sklearn.metrics import roc_auc_score

from kalibrasyon import ogren, uygula

# Elle kurulmus tahminler (modeldeki gibi dusuk aylik olasiliklar) ve gerceklesen sonuclar
BATMA = np.array([0.001, 0.002, 0.004, 0.008, 0.010, 0.020, 0.040, 0.060, 0.090, 0.150])
ERKEN = np.array([0.030, 0.005, 0.020, 0.010, 0.060, 0.015, 0.002, 0.040, 0.001, 0.025])
P = np.column_stack([1 - BATMA - ERKEN, BATMA, ERKEN])
Y = np.array([0, 2, 0, 1, 0, 2, 0, 1, 0, 1])
W = np.where(Y == 0, 20.0, 1.0)      # egitim setindeki agirliklar
KATSAYILAR = {1: (0.9, -0.4), 2: (1.1, 0.3)}


@pytest.mark.parametrize("kat", [KATSAYILAR, {1: (0.5, 1.0), 2: (1.5, -1.0)}], ids=["hafif", "guclu"])
@pytest.mark.parametrize("k", [1, 2], ids=["batma", "erken"])
def test_siralama_korunur_auc_degismez(kat, k):
    q = uygula(P, kat)
    assert (np.argsort(q[:, k]) == np.argsort(P[:, k])).all()
    assert roc_auc_score(Y == k, q[:, k], sample_weight=W) == roc_auc_score(Y == k, P[:, k], sample_weight=W)


def test_batma_arti_erken_1den_kucuk_ve_satir_toplami_1():
    q = uygula(P, KATSAYILAR)
    assert (q[:, 1] + q[:, 2] < 1).all()
    assert (q > 0).all()
    np.testing.assert_allclose(q.sum(axis=1), 1)


def test_birim_katsayi_olasiligi_degistirmez():
    np.testing.assert_allclose(uygula(P, {1: (1.0, 0.0), 2: (1.0, 0.0)}), P)


def test_bilinen_deger():
    # logit(0,5) = 0 -> q = sigmoid(b); b = ln(1/3) -> 0,25
    q = uygula(np.array([[0.4, 0.5, 0.1]]), {1: (2.0, np.log(1 / 3)), 2: (1.0, 0.0)})
    np.testing.assert_allclose(q, [[0.65, 0.25, 0.10]])


def test_0_ve_1_olasiliklarda_sonsuz_ya_da_nan_yok():
    assert np.isfinite(uygula(np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]), KATSAYILAR)).all()


def test_girdi_dizisi_degismez():
    once = P.copy()
    uygula(P, KATSAYILAR)
    np.testing.assert_array_equal(P, once)


def test_ogrenilen_donusum_fazla_tahmini_duzeltir():
    """Model iki olayda da 2 kat fazla tahmin ediyor; kalibrasyon sonrasi agirlikli tahmin / gercek = 1."""
    satirlar = []      # (tahmin, y, agirlik): tahmin %2 -> gercek %1, tahmin %10 -> gercek %5
    for tahmin, oran in [(0.02, 1), (0.10, 5)]:
        satirlar += [(tahmin, 0, 100 - 2 * oran), (tahmin, 1, oran), (tahmin, 2, oran)]
    t, y, w = np.array(satirlar, dtype=float).T
    p = np.column_stack([1 - 2 * t, t, t])
    kat = ogren(p, y, w)
    q = uygula(p, kat)
    for k in (1, 2):
        assert kat[k][0] > 0                                                     # monoton
        assert np.sum(w * p[:, k]) / np.sum(w * (y == k)) == pytest.approx(2)    # once
        assert np.sum(w * q[:, k]) / np.sum(w * (y == k)) == pytest.approx(1, abs=1e-4)
