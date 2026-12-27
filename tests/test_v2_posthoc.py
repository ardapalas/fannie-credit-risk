"""Sonradan eklenen eyalet analizi. SENTETIK veri."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "covid" / "v2"))
import posthoc_v2 as ph                 # noqa: E402


def test_training_rate_is_weighted_and_only_uses_training_rows():
    t = pd.DataFrame({"property_state": ["FL"] * 4 + ["TX", "FL", "FL"], "issizlik_eyalet": [4.0, 4.0, 4.04, 3.2, 4.0, 4.0, 4.0],
                      "y": [1, 0, 0, 0, 1, 1, 1], "agirlik": [1.0, 20, 20, 20, 1, 1, 1], "ay": pd.Timestamp("2017-12-01").date(),
                      "bolum": ["egitim"] * 6 + ["dogrulama"]})
    t.loc[5, "ay"] = pd.Timestamp("2008-01-01").date()
    r = ph.training_rate(t).set_index("unemployment_from")
    assert r.loc[4.0, "training_defaults"] == 1 and r.loc[4.0, "monthly_default_pct"] == round(100 / 41, 3)
    assert r.loc[3.0, "training_defaults"] == 0


def test_monthly_share_splits_expected_defaults():
    d = pd.DataFrame({"property_state": ["FL", "TX", "TX"]})
    months = [pd.Timestamp("2020-03-01")]
    macro = pd.DataFrame({"property_state": ["FL"], "ay": months, "issizlik_eyalet": [4.0]})
    q = np.array([[[0.5, 0], [0.1, 0], [0.2, 0]]])
    r = ph.monthly_share(d, {"m": q}, months, macro).iloc[0]
    assert (r["expected_in_state"], r["expected_elsewhere"], r["state_unemployment"]) == (0.5, 0.3, 4.0)
