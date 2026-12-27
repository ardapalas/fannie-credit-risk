"""Kucuk hucre kurali ve sekiller: data/covid/v2/full -> reports/covid/v2 (1. asamanin covid_publish fonksiyonlariyla).

Kullanim (proje kokunden, compare_v2.py'den sonra):
    python src/covid/v2/publish_v2.py

Kural: < 30 kredi ya da olay iceren hucre yazilmaz ve yayimlanan sayilardan cikarma yoluyla da bulunamaz.
- 'PR haric' satirlari: asil karsilastirmadan farki 255 kredidir (arindirilmis tanimda birkac batma). Bu yuzden olay sayisi ve
  gerceklesen oran yazilmaz; tahmin/gerceklesen orani ve uzaklik yalniz ham tanimda (PR'de >= 30 batma) 2 ondalikla yazilir, cunku ayni
  payda birkac modelin satirinda tekrarlaninca kesisim gizli sayiyi verir. Yargi verdicts.csv'dedir. Yalniz 24 ay, batma.
- Aylik tablo: gerceklesen gizliyse v2'nin alarm bayraklari da bos; iki modelin esikleri birlikte sayiyi dar bir araliga sikistiriyordu.
- Diger kusaklar: covid_publish'teki gibi ham disi tanimlarda olay sayisi en yakin 10'a yuvarlanir.
"""
import numpy as np
import pandas as pd

import v2_paths as vp
import covid_paths as cp
import covid_publish as pub
import covid_report as cr
from compare_v2 import COHORTS, FULL, MAIN, NO_PR, PRIMARY, SEED_MODELS

AS_IS = ["bootstrap", "verdicts", "score_psi", "score_psi_crossings", "macro_channels", "predicted_curves", "validation_2017",
         "validation_2017_storms", "posthoc_state_monthly", "posthoc_state_training"]
# COVID donemi olay sayisi icermez; dogrulama ve egitim sayilari >= 30 (asagida denetlenir)


def drop_no_pr(full):
    """PR haric: yalniz onceden belirlenen satirlar."""
    return full[(full["cohorts"] != NO_PR) | ((full["horizon"] == 24) & (full["event"] == "default"))]


def publish_level(full):
    t = drop_no_pr(full).reset_index(drop=True)
    no_pr, other = t["cohorts"] == NO_PR, t["definition"] != "raw"
    assert t.loc[~no_pr, "events"].min() >= pub.MIN
    n = pd.Series(np.where(other, pub.tens(t["events"]), t["events"]), index=t.index)
    t["realized_pct"] = (100 * n / t["loans"]).round(4)
    t["ratio"] = (t["predicted_pct"] / t["realized_pct"]).round(4)
    t["distance"] = np.log(t["ratio"]).abs().round(4)
    for c in ("ratio", "distance"):
        t.loc[no_pr, c] = t.loc[no_pr, c].round(2)
    t.loc[no_pr & other, ["ratio", "distance"]] = np.nan
    t["events"] = n.mask(no_pr)
    t.loc[no_pr, "realized_pct"] = np.nan
    t["predicted_pct"] = t["predicted_pct"].round(4)
    return t


def publish_ranking(full):
    t = pub.publish_ranking(drop_no_pr(full).reset_index(drop=True))
    t[["events", "loan_months"]] = t[["events", "loan_months"]].mask(t["cohorts"] == NO_PR)
    t[["auc", "auc_within_month"]] = t[["auc", "auc_within_month"]].round(4)
    return t


def publish_performance(full):
    """v1 satirlari 1. asamanin yayimlanan tablosudur; v2'de gerceklesenler ayni kuralla gizlenir."""
    curves = pd.read_csv(cp.FULL / "realized_curves.csv")
    old = pd.read_csv(cp.REPORTS / "monthly_performance.csv").assign(model="v1")
    share, key = ["dq30_pct", "dq90_pct"], ["group", "month"]           # gecikme paylari modelden bagimsiz: 1. asamadan
    v2 = full[full["model"] == MAIN].drop(columns=share).merge(full.loc[full["model"] == "v1", key + share], on=key, validate="1:1")
    new = pub.publish_performance(v2, curves).assign(month=lambda d: d["month"].dt.strftime("%Y-%m-%d"))
    for k in ("raw", "adjusted"):
        flags = [f"alarm_high_{k}", f"alarm_low_{k}"]
        new[flags] = new[flags].astype(object).mask(new[f"actual_{k}"].isna())
    actual = ["actual_raw", "actual_adjusted"]
    assert (new[actual].isna().to_numpy() == old[actual].isna().to_numpy()).all()
    assert np.allclose(new[actual], old[actual], equal_nan=True)
    return pd.concat([old, new], ignore_index=True)


def publish(target=None):
    f = {p.stem: pd.read_csv(p) for p in sorted(FULL.glob("*.csv"))}
    out = {k: f[k] for k in AS_IS}
    assert min(f["validation_2017_storms"]["defaults"].min(), f["posthoc_state_training"]["training_defaults"].min()) >= pub.MIN
    out["posthoc_state_effect"] = publish_level(f["posthoc_state_effect"]).round({"auc_within_month": 4})
    out["level"], out["ranking"] = publish_level(f["level"]), publish_ranking(f["ranking"])
    out["monthly_performance"] = publish_performance(f["monthly_performance"])
    assert set(out) == set(f), set(out) ^ set(f)        # yeni tablo kuralsiz yayimlanamaz
    target = target or vp.REPORTS
    for k, t in out.items():
        t.to_csv(target / f"{k}.csv", index=False)
        print(f"{k}: {len(t)} satir")
    return out


# ----------------------------------------------------------------- sekiller (yalniz yayimlanan tablolardan)
V1, V2 = cr.MODEL, cr.INK                               # v2 her sekilde koyu: ici bos isaret ya da kesikli cizgi
DEFINITION_TR = {"raw": "Ham (90+ gün)", "adjusted": "Arındırılmış", "grace3": "3 ay ek süre", "c_onset": "C başlangıcı",
                 "ever_assisted": "Yardım alan yalnız zararla batar"}
NOTE = "Test sonrası, keşif amaçlı. Şubat 2020'de açık ve daha önce batmamış krediler; %5 örneklem; gerçekleşen makro. v2: tohum 42."


def dumbbell(ax, a, b, fmt):
    for i, (x, y) in enumerate(zip(a, b)):
        ax.plot([x, y], [i, i], color=cr.GRID, lw=3, zorder=1, solid_capstyle="round")
        left, right = min(x, y), max(x, y)
        ax.annotate(fmt(left), (left, i), xytext=(-9, 0), textcoords="offset points", ha="right", va="center", fontsize=8.5, color=cr.INK)
        ax.annotate(fmt(right), (right, i), xytext=(9, 0), textcoords="offset points", ha="left", va="center", fontsize=8.5, color=cr.INK)
    rows = range(len(a))
    ax.scatter(a, rows, s=70, color=V1, label="model-v1 (2005–2008)", zorder=3)
    ax.scatter(b, rows, s=70, facecolor=cr.SURFACE, edgecolor=V2, linewidth=2.6, label="model-v2 (2005–2016)", zorder=3)
    ax.grid(False)
    ax.set_ylim(len(a) - 0.5, -0.5)


def fig_level(level):
    x = level[(level["portfolio"] == "covid") & (level["cohorts"] == PRIMARY) & (level["horizon"] == 24) & (level["event"] == "default")
              & (level["calibration"] == "own")].pivot(index="definition", columns="model", values="ratio").loc[list(DEFINITION_TR)]
    fig, ax = cr.plt.subplots(figsize=(9.5, 4.2), facecolor=cr.SURFACE)
    cr.style(ax)
    dumbbell(ax, x["v1"], x[MAIN], lambda v: cr.tr(v, 2))
    ax.set_xscale("log")
    ax.axvline(1, color=cr.INK, lw=1)
    ticks = [t for t in (0.125, 0.25, 0.5, 1, 2, 4, 8, 16) if x.min().min() / 2.2 < t < x.max().max() * 2.2]
    ax.set_xlim(x.min().min() / 1.4, x.max().max() * 1.4)
    ax.set_xticks(ticks, [cr.tr(t, 3).rstrip("0").rstrip(",") for t in ticks])
    ax.xaxis.set_minor_locator(cr.matplotlib.ticker.NullLocator())
    ax.set_yticks(range(len(x)), list(DEFINITION_TR.values()))
    ax.set_xlabel("Tahmin / gerçekleşen, 24 ay (logaritmik; 1 = tam isabet)", color=cr.SECOND, fontsize=9)
    cr.top_legend(fig, ax)
    cr.save(fig, "level_ratio.png", "Batma seviyesi, 2018–2019 kuşakları: tahmin / gerçekleşen", NOTE, top=0.86)


def fig_ranking(ranking):
    r = ranking[(ranking["portfolio"] == "covid") & (ranking["horizon"] == 24) & (ranking["event"] == "default")]
    groups = [c for c in COHORTS if c != "2013-2019"]
    fig, axes = cr.plt.subplots(1, 2, figsize=(11, 3.7), facecolor=cr.SURFACE, sharey=True, sharex=True)
    for ax, k in zip(axes, ("raw", "adjusted")):
        x = r[r["definition"] == k].pivot(index="cohorts", columns="model", values="auc_within_month").loc[groups]
        cr.style(ax)
        dumbbell(ax, x["v1"], x[MAIN], lambda v: cr.tr(v, 3))
        for i, g in enumerate(groups):
            ax.scatter(x.loc[g, SEED_MODELS[1:]], [i + 0.22] * len(SEED_MODELS[1:]), s=60, marker="|", color=V2, zorder=2, label=None if i else "v2, tohum 43 ve 44")
        ax.set_yticks(range(3), ["2013–2016\n(geçmişi v2 eğitiminde)", "2017\n(v2 kalibrasyonunda)", "2018–2019\n(ikisi de görmedi)"])
        ax.set_title({"raw": "Ham tanım", "adjusted": "Arındırılmış tanım"}[k], color=cr.INK, fontsize=10, loc="left")
        ax.set_xlabel("Aynı ay içi batma AUC'si, 24 ay", color=cr.SECOND, fontsize=9)
        ax.margins(x=0.25)
        ax.xaxis.set_major_formatter(cr.matplotlib.ticker.FuncFormatter(lambda v, _: cr.tr(v, 3)))
    cr.top_legend(fig, axes[0])
    cr.save(fig, "ranking_auc.png", "Batma sıralaması, kuşak grubuna göre", NOTE, top=0.84)


def fig_monthly(perf):
    x = perf[perf["group"] == "2013-2019"].assign(month=lambda d: pd.to_datetime(d["month"]))
    fig, ax = cr.plt.subplots(figsize=(10.5, 4.6), facecolor=cr.SURFACE)
    cr.style(ax, 1)
    a, b = (x[x["model"] == m].set_index("month") for m in ("v1", MAIN))
    for t, c, color, label, dash in ((a, "actual_raw", cr.RAW, "Gerçekleşen, ham", "-"), (a, "actual_adjusted", cr.ADJ, "Gerçekleşen, arındırılmış", "-"),
                                     (a, "predicted_raw", V1, "model-v1", "-"), (b, "predicted_raw", V2, "model-v2", (0, (4, 2)))):
        ax.plot(t.index, 100 * t[c] / t["loans_adjusted" if "adjusted" in c else "loans_raw"], color=color, ls=dash, lw=2, label=label)
    ax.set_ylim(0)
    for when, height, text in (("2020-03-01", 0.36, "v2, Mart 2020"), ("2021-10-01", 0.42, "v2, Ekim 2021")):   # README: sonradan eklenen analiz
        t = pd.Timestamp(when)
        ax.annotate(f"{text}:\nFlorida işsizliği %4,0", (t, 100 * b.loc[t, "predicted_raw"] / b.loc[t, "loans_raw"]), xytext=(t - pd.DateOffset(months=4), height),
                    ha="center", fontsize=8, color=cr.SECOND, arrowprops={"arrowstyle": "-", "color": cr.MUTED, "lw": 0.8})
    ax.xaxis.set_major_formatter(cr.matplotlib.dates.DateFormatter("%m.%Y"))
    ax.xaxis.set_major_locator(cr.matplotlib.dates.MonthLocator(bymonth=(1, 7)))
    cr.top_legend(fig, ax)
    cr.save(fig, "monthly_default_rate.png", "Aylık batma oranı, 2013–2019 kuşakları: iki model ve gerçekleşen",
            "Test sonrası, keşif amaçlı. O ay riskteki kredilerin yüzdesi; gerçekleşen makro. Boşluk: 30'dan az batma, gizli.")


def figures(folder=None):
    folder = folder or vp.REPORTS
    cr.plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]
    t = {k: pd.read_csv(folder / f"{k}.csv") for k in ("level", "ranking", "monthly_performance")}
    with cp.redirected(cp, REPORTS=folder):             # covid_report.save buraya yazar
        fig_level(t["level"])
        fig_ranking(t["ranking"])
        fig_monthly(t["monthly_performance"])


if __name__ == "__main__":
    publish()
    figures()
