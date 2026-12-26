"""src/covid/covid_publish.py: 30'dan az olay gizli ve cikarma yoluyla bulunamaz. SENTETIK veri."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "covid"))
import covid_publish as pub             # noqa: E402


def test_suppress_adds_neighbour_when_hidden_total_is_small():
    assert pub.suppress(pd.Series([5, 100, 40])).tolist() == [True, False, True]     # 5 tek basina bulunabilirdi
    assert pub.suppress(pd.Series([20, 25, 40])).tolist() == [True, True, False]     # toplam 45, yeterli
    assert pub.suppress(pd.Series([30, 31])).tolist() == [False, False]


def test_month_pools_have_enough_events_and_end_at_breaks():
    counts = pd.Series(10, index=range(1, 25))
    pools = pub.month_pools(counts)
    assert [m for p in pools for m in p] == list(range(1, 25))
    assert all(counts[p].sum() >= 30 for p in pools)
    assert {12, 24} <= {p[-1] for p in pools}
    counts[[23, 24]] = 0
    assert pub.month_pools(counts)[-1][-1] == 24
    with pytest.raises(AssertionError):
        pub.month_pools(pd.Series(1, index=range(1, 25)))


def curves(defaults, portfolio="covid", definition="raw"):
    d = pd.DataFrame({"month": range(1, 25), "defaults": defaults, "prepayments": 100})
    d["at_risk"] = 10_000 - (d["defaults"] + d["prepayments"]).cumsum().shift(1, fill_value=0)
    d["batma"], d["erken"] = d["defaults"].cumsum() / 10_000, d["prepayments"].cumsum() / 10_000
    return d.assign(group="g", portfolio=portfolio, definition=definition)


def test_published_curve_hides_small_months_even_by_difference():
    full = curves([5, 8, 40] + [50] * 21)
    t = pub.publish_curves(full).set_index("month")
    assert "at_risk" not in t and (t["loans"] == 10_000).all()
    assert t["batma"].first_valid_index() == 3 and t.loc[3, "defaults"] == 53
    steps = (t["batma"].dropna() * 10_000).diff().dropna()
    assert steps.min() >= 30 and t["defaults"].sum() == full["defaults"].sum()
    assert t.loc[24, "batma"] == pytest.approx(full["batma"].iloc[-1])


def test_performance_hides_months_pooled_in_curves():
    c = pd.concat([curves([5, 40] + [50] * 22, d, k) for d, k in (("covid", "raw"), ("covid", "adjusted"), ("precovid", "raw"))])
    months = pd.date_range("2019-01-01", "2020-06-01", freq="MS")
    f = pd.DataFrame({"group": "g", "month": months.astype(str), "loans_raw": 50_049, "loans_adjusted": 50_049,
                      "actual_raw": 50, "actual_adjusted": 50, "dq30_pct": 1.0, "dq90_pct": 1.0})
    f["loans_raw"] = 50_049 - 7 * f.index                     # ardisik fark 7 kapanis
    f.loc[3, "actual_raw"] = 12
    f.loc[f["month"].str[:7] == "2020-03", "actual_raw"] = 5
    published = pub.publish_performance(f, c)
    assert (published["loans_raw"] % 100 == 0).all()
    t = published.set_index("month")["actual_raw"]
    assert t[["2020-03-01", "2020-04-01"]].isna().all()       # Nisan >= 30 ama egride Mart ile birlesik
    hidden = t.isna()                                         # Nisan 2019 + toplami bilinen iki pencerede birer komsu
    assert hidden["2019-04-01"] and hidden["2019"].sum() == 3 and hidden["2019-03-01":"2020-02-01"].sum() >= 2
    assert t["2020-05-01"] == 50


def test_rates_do_not_reveal_hidden_month_when_loans_are_censored():
    """Saldiri: erken kapanis sayisi / oran farki -> riskteki kredi -> gizli batma. Kayittan cikan krediler var."""
    d, p, left = np.array([50] * 13 + [17] + [50] * 10), np.array([900] * 24), np.array([10] * 24)
    risk = 100_000 - np.concatenate([[0], np.cumsum(d + p + left)[:-1]])
    s = np.concatenate([[1], np.cumprod(1 - (d + p) / risk)[:-1]])
    full = pd.DataFrame({"month": range(1, 25), "at_risk": risk, "defaults": d, "prepayments": p, "batma": np.cumsum(s * d / risk),
                         "erken": np.cumsum(s * p / risk), "group": "g", "portfolio": "covid", "definition": "raw"})
    t = pub.publish_curves(full).set_index("month")
    assert np.isnan(t.loc[14, "defaults"])
    step = np.diff(np.concatenate([[0], t["erken"]]))[13:15]
    low, high = 900 / (step + 1e-5), 900 / (step - 1e-5)      # risk / sagkalim araligi, yuvarlama payiyla
    assert (high - low).min() > 30                            # belirsizlik gizli hucreden buyuk
    exact = 900 / np.diff(np.concatenate([[0], full["erken"]]))[13:15]
    assert ((low < exact) & (exact < high)).all()


def test_precovid_curve_only_at_horizons_and_other_definitions_rounded():
    t = pub.publish_curves(curves([43] * 24, "precovid"))
    assert t.loc[t["batma"].notna(), "month"].tolist() == [12, 24] == t.loc[t["erken"].notna(), "month"].tolist()
    t = pub.publish_curves(curves([43] * 24, definition="adjusted"))
    assert (t["defaults"].dropna() % 10 == 0).all() and np.allclose(t["batma"].dropna(), t["batma"].dropna().round(4))


def test_outcome_pools_small_categories():
    n = {"current": 500, "dq_30_60": 80, "dq_90_plus": 100, "prepaid": 301, "loss_closure": 12, "other": 7}
    f = pd.DataFrame([{"loans": 1001, "current_with_C_pct": 0.0, **{f"{k}_pct": v / 10 for k, v in n.items()}}])
    r = pub.publish_outcome(f).iloc[0]
    assert r["pooled_categories"] == "dq_30_60+loss_closure+other" and r["pooled_pct"] == pytest.approx(9.9)
    assert r["loans"] == 1000                                 # tam payda egri toplamiyla karsilastirilamaz
    assert np.isnan(r["loss_closure_pct"]) and np.isnan(r["current_with_C_pct"]) and r["prepaid_pct"] == pytest.approx(30.1)


def test_breakdown_and_assistance_hide_events():
    f = pd.DataFrame({"group": "g", "loans": 1000, "predicted_default_pct": 1.0, "raw_default_pct": [0.5, 4.0, 9.0], "ratio_raw": 1.0,
                      "adjusted_default_pct": 5.0, "ratio_adjusted": 1.0, "realized_prepay_pct": 50.0})
    t = pub.publish_breakdown(f)
    assert t["raw_default_pct"].isna().tolist() == t["ratio_raw"].isna().tolist() == [True, True, False]
    assert t[["adjusted_default_pct", "ratio_adjusted", "realized_prepay_pct"]].notna().all().all()
    a = pd.DataFrame({"group": "g", "month": "m", "loans": 1000, "forbearance_pct": [0.0, 0.0], "covid_deferral_pct": [5.0, 6.0],
                      "dq90_pct": [4.0, 5.0], "field102_filled": [100.0, 99.0], "field106_filled": [0.5, 50.0], "field83_filled": 0.0})
    t = pub.publish_assistance(a.assign(loans=[1012, 1000]))
    assert t["loans"].tolist() == [1000, 1000]
    assert t["forbearance_pct"].isna().all() and t["dq90_pct"].notna().all()
    assert t["field102_filled"].isna().tolist() == [False, True] and t["field106_filled"].isna().tolist() == [True, False]
    assert (t["field83_filled"] == 0).all()


def test_ratio_does_not_reveal_rounded_count():
    """Saldiri: tahmin / oran x kredi -> gercek olay sayisi (572); ham disinda yalniz 570 bulunabilmeli."""
    n, loans = np.array([20_000, 572]), 476_528
    f = pd.DataFrame({"definition": ["raw", "ever_assisted"], "loans": loans, "realized_pct": 100 * n / loans,
                      "predicted_real_macro_pct": 0.9866, "predicted_fixed_macro_pct": 0.3378})
    for c in ("real", "fixed"):
        f[f"ratio_{c}_macro"] = f[f"predicted_{c}_macro_pct"] / f["realized_pct"]
    t = pub.publish_level(f)
    for c in ("real", "fixed"):
        found = t[f"predicted_{c}_macro_pct"] / t[f"ratio_{c}_macro"] * loans / 100
        assert found.iloc[1] == pytest.approx(570, abs=0.5)
    assert t["realized_pct"].iloc[1] * loans / 100 == pytest.approx(570, abs=0.5)
    assert t["realized_pct"].iloc[0] == f["realized_pct"].iloc[0]
