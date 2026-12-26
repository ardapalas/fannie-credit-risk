"""Tahmin - gerceklesen karsilastirmasi: seviye, siralama, kirilimlar ve sekiller (kesif amacli).

Kullanim (proje kokunden, covid_monitoring.py'den sonra):
    python src/covid/covid_report.py

Cikti (toplu, gizleme YOK): data/covid/full/*.csv. Kucuk hucre kurali ve sekiller: covid_publish.py
(figures() yalniz yayimlanan, gizlenmis tablolardan cizer).
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

import covid_paths as cp
import covid_forecast as cf
import covid_outcomes as co
from covid_monitoring import SCORE, THRESHOLDS, read_scores

HORIZONS = co.HORIZONS
CHANNEL_SAMPLE = 50_000
CHANNELS = {   # hangi degiskenler gercek yolu izler; digerleri Subat 2020 degerinde kalir
    "fixed": [], "unemployment_only": ["issizlik_eyalet", "issizlik_degisim"], "house_price_only": ["guncel_ltv"],
    "rate_only": ["faiz_farki"], "all_real": ["issizlik_eyalet", "issizlik_degisim", "guncel_ltv", "faiz_farki"]}


# ----------------------------------------------------------------- seviye
def window(snapshot, horizon=cf.HORIZON):
    return [snapshot + pd.DateOffset(months=t) for t in range(1, horizon + 1)]


def predicted_chain(group, ids, snapshot):
    """Portfoyun gercek makrolu tahmini: ortalama egri + kredi basina 12/24 ay birikimli olasiliklar."""
    qs = ((q["q_default"].to_numpy(float), q["q_prepay"].to_numpy(float))
          for q in (read_scores(group, m).loc[ids] for m in window(snapshot)))
    curve, loan = [], pd.DataFrame({"kredi_id": ids})
    for t, (c1, c2, s) in enumerate(cf.chain(qs), start=1):
        curve.append({"month": t, "batma": c1.mean(), "erken": c2.mean(), "acik": s.mean()})
        if t in HORIZONS:
            loan[f"pred_default_{t}"], loan[f"pred_prepay_{t}"] = c1, c2
    return pd.DataFrame(curve), loan


def level_table(realized, predicted, fixed):
    """Her grup x portfoy x ufuk x tanim: tahmin (gercek / sabit makro), gerceklesen, oranlar."""
    rows = []
    keys = ["group", "portfolio"]
    p, f = predicted.set_index(keys + ["month"]), fixed.set_index(keys + ["month"])
    for (g, name, d), r in realized.groupby(keys + ["definition"], sort=False):
        r = r.set_index("month")
        for h in HORIZONS:
            for event in ("batma", "erken"):
                a, b, c = p.loc[(g, name, h), event], f.loc[(g, name, h), event], r.loc[h, event]
                rows.append({"group": g, "portfolio": name, "definition": d, "horizon": h,
                             "event": {"batma": "default", "erken": "prepay"}[event], "loans": int(r.loc[1, "at_risk"]),
                             "predicted_real_macro_pct": 100 * a, "predicted_fixed_macro_pct": 100 * b, "realized_pct": 100 * c,
                             "ratio_real_macro": a / c, "ratio_fixed_macro": b / c})
    return pd.DataFrame(rows)


def pool_small(keys, minimum=cp.MIN_LOANS):
    """30'dan az kredili hucreleri tek hucrede toplar; toplam da kucukse en kucuk komsu katilir. Yalnizca gizlemek
    yetmez: tek gizli hucre, yayimlanan toplamdan cikarilarak bulunabilir."""
    n = keys.value_counts().sort_values(kind="stable")
    small = list(n.index[n < minimum])
    if not small:
        return keys
    while n[small].sum() < minimum and len(small) < len(n):
        small.append(next(k for k in n.index if k not in small))
    return keys.where(~keys.isin(small), "+".join(sorted(small)))


def breakdown(d, loan, by, snapshot):
    """Kusak yili / eyalet: 24 ay tahmin ve gerceklesen; kucuk hucreler birlestirilir."""
    x = d.merge(loan, on="kredi_id")
    x[by] = pool_small(x[by].astype(str))
    rows = []
    for key, g in x.groupby(by, observed=True):
        raw, adj = (co.realized_curve(g, k, snapshot).loc[24] for k in ("raw", "adjusted"))
        rows.append({by: key, "loans": len(g), "predicted_default_pct": 100 * g["pred_default_24"].mean(),
                     "raw_default_pct": 100 * raw["batma"], "adjusted_default_pct": 100 * adj["batma"],
                     "predicted_prepay_pct": 100 * g["pred_prepay_24"].mean(), "realized_prepay_pct": 100 * raw["erken"]})
    t = pd.DataFrame(rows)
    t["ratio_raw"] = t["predicted_default_pct"] / t["raw_default_pct"].where(t["raw_default_pct"] > 0)
    t["ratio_adjusted"] = t["predicted_default_pct"] / t["adjusted_default_pct"].where(t["adjusted_default_pct"] > 0)
    assert t["loans"].min() >= cp.MIN_LOANS
    return t


# ----------------------------------------------------------------- siralama
def auc(y, p):
    return roc_auc_score(y, p) if 0 < np.sum(y) < len(y) else float("nan")


def ranking(group, d, name, snapshot):
    """Kredi-ay AUC'si (portfoy kredileri, riskte olduklari aylar). within_month: aylarin AUC'sinin olay sayisiyla
    agirlikli ortalamasi -> makronun aydan aya degismesinin etkisi disarida, ayni ay icindeki siralama."""
    x = d[d[f"in_{name}"]].reset_index(drop=True)
    store = {k: [] for k in co.DEFINITIONS}
    for t, m in enumerate(window(snapshot), start=1):
        q = read_scores(group, m).loc[x["kredi_id"]]
        q1, q2 = q["q_default"].to_numpy(), q["q_prepay"].to_numpy()
        for k in co.DEFINITIONS:
            risk = (x[f"month_{k}"] >= m).to_numpy()
            y = np.where(x[f"month_{k}"] == m, x[f"event_{k}"], 0)[risk]
            store[k].append((t, y, q1[risk], q2[risk]))
    rows = []
    for k in (co.DEFINITIONS if name == "covid" else ["raw"]):
        for h in HORIZONS:
            part = [s for s in store[k] if s[0] <= h]
            y = np.concatenate([s[1] for s in part])
            for code, event, j in ((1, "default", 2), (2, "prepay", 3)):
                n = np.array([(s[1] == code).sum() for s in part])
                monthly = np.array([auc(s[1] == code, s[j]) for s in part])
                ok = ~np.isnan(monthly)
                rows.append({"group": group, "portfolio": name, "definition": k, "horizon": h, "event": event,
                             "loan_months": len(y), "events": int(n.sum()),
                             "auc": auc(y == code, np.concatenate([s[j] for s in part])),
                             "auc_within_month": float(np.average(monthly[ok], weights=n[ok])) if ok.any() else float("nan")})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------- hangi makro kanal?
def macro_channels(d, macro, m, snapshot):
    """50 bin kredilik orneklem: makro degiskenlerin her biri tek basina gercek yolu izlerse 12/24 ay tahmin."""
    x = d.sort_values("kredi_id").sample(min(CHANNEL_SAMPLE, len(d)), random_state=42).reset_index(drop=True)
    base = cf.month_features(x, macro, snapshot)
    out = {k: [] for k in CHANNELS}
    for month in window(snapshot):
        real = cf.month_features(x, macro, month)
        for k, columns in CHANNELS.items():
            z = base.copy()
            z["yas"] = real["yas"]
            z[columns] = real[columns]
            q = cf.score(z, m)
            out[k].append((q[:, 1], q[:, 2]))
    rows = []
    for k, qs in out.items():
        for t, (c1, c2, _) in enumerate(cf.chain(qs), start=1):
            if t in HORIZONS:
                rows.append({"channel": k, "horizon": t, "predicted_default_pct": 100 * c1.mean(), "predicted_prepay_pct": 100 * c2.mean()})
    return pd.DataFrame(rows).assign(loans=len(x))


def macro_path(d, macro, snapshot):
    """Portfoyun (Subat 2020 bilesimi sabit) ortalama makro ozellikleri, ay ay."""
    rows = []
    for m in [snapshot] + window(snapshot):
        x = cf.month_features(d, macro, m)
        rows.append({"month": f"{m:%Y-%m}", **x[["issizlik_eyalet", "issizlik_degisim", "guncel_ltv", "faiz_farki"]].mean()})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------- sekiller
SURFACE, INK, SECOND, MUTED, GRID = "#ffffff", "#191919", "#666666", "#8a8a8a", "#e6e6e6"
MODEL, RAW, ADJ, FOURTH, FIFTH, SIXTH = "#257de0", "#f47230", "#00b894", "#f2a600", "#6a4ce2", "#ec4647"   # dataviz paleti
GROUP_TITLE = {"2013-2019": "2013–2019 kuşakları (asıl)", "2005-2012": "2005–2012 kuşakları (karşılaştırma)"}


def tr(x, digits=1):
    return f"{x:.{digits}f}".replace(".", ",")


def style(ax, percent=None):
    ax.set_facecolor(SURFACE)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=SECOND, labelsize=8.5, length=0)
    if percent is not None:
        # 2,5 adimi yok: %1,75 gibi degerler tek ondalikla "%1,8" yazilip yaniltirdi
        ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(nbins=6, steps=[1, 2, 5, 10]))
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: "%" + tr(v, percent)))


def save(fig, name, title, note, top=0.86):
    fig.text(0.012, 0.985, title, ha="left", va="top", color=INK, fontsize=12.5, fontweight="bold")
    fig.text(0.012, 0.012, note, color=MUTED, fontsize=7.5, ha="left", va="bottom")
    fig.tight_layout(rect=(0, 0.05, 1, top))
    fig.savefig(cp.REPORTS / name, dpi=160, facecolor=SURFACE)
    plt.close(fig)


def top_legend(fig, ax, ncol=4):
    h, l = ax.get_legend_handles_labels()
    fig.legend(h, l, loc="upper left", bbox_to_anchor=(0.005, 0.945), ncol=ncol, frameon=False, fontsize=9, labelcolor=SECOND)


NOTE = "Test sonrası, keşif amaçlı. Şubat 2020'de açık ve daha önce batmamış krediler; %5 örneklem. 1. ay = Mart 2020."


def fig_curves(realized, predicted, fixed, event, name, title, digits):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.9), facecolor=SURFACE, sharey=True)
    for ax, g in zip(axes, cp.GROUPS):
        style(ax, digits)
        sel = lambda t: t[(t["group"] == g) & (t["portfolio"] == "covid")].set_index("month")[event].dropna() * 100   # noqa: E731
        lines = [(sel(realized[realized["definition"] == "raw"]), RAW, "-", "Gerçekleşen, ham tanım" if event == "batma" else "Gerçekleşen"),
                 (sel(predicted), MODEL, "-", "Model, gerçek makro"), (sel(fixed), MODEL, (0, (2, 2)), "Model, makro Şubat 2020'de sabit")]
        if event == "batma":
            lines.insert(1, (sel(realized[realized["definition"] == "adjusted"]), ADJ, "-", "Gerçekleşen, arındırılmış"))
        last = sorted((s.loc[24], i) for i, (s, *_ ) in enumerate(lines))
        gap = 0.055 * max(realized.loc[realized["portfolio"] == "covid", event].max(), predicted[event].max()) * 100
        y_text = {}
        prev = -np.inf
        for v, i in last:                       # cakisan uc etiketlerini ayir
            prev = max(v, prev + gap)
            y_text[i] = prev
        for i, (s, color, ls, label) in enumerate(lines):
            ax.plot(s.index, s, color=color, lw=2, ls=ls, label=label, solid_capstyle="round")
            ax.text(24.4, y_text[i], "%" + tr(s.loc[24], digits), va="center", fontsize=8.5, color=INK)
        ax.set_title(GROUP_TITLE[g], color=INK, fontsize=10, loc="left")
        ax.set_xticks([1, 6, 12, 18, 24])
        ax.set_xlim(0.5, 27)
        ax.set_ylim(0)
        ax.set_xlabel("Ay (1 = Mart 2020, 24 = Şubat 2022)", color=SECOND, fontsize=9)
    top_legend(fig, axes[0])
    save(fig, name, title, NOTE)


def fig_status(s):
    fig, ax = plt.subplots(figsize=(9.5, 3.7), facecolor=SURFACE)
    style(ax)
    ax.grid(False)
    s = s.iloc[::-1].reset_index(drop=True)
    from_fc = s["raw_default_pct_from_F_or_C"]
    rest = s["raw_default_pct"] - from_fc
    ax.barh(s.index, from_fc, height=0.42, color=RAW, edgecolor=SURFACE, linewidth=2, label="90+ ayında F ya da C (erteleme) durumunda")
    ax.barh(s.index, rest, left=from_fc, height=0.42, color=ADJ, edgecolor=SURFACE, linewidth=2, label="Ertelemede değil")
    for i, r in s.iterrows():
        ax.text(from_fc[i] / 2, i, f"%{tr(from_fc[i], 2)}  (batanlar içinde payı %{tr(r['F_or_C_pct'], 1)})", ha="center", va="center", fontsize=9, color=INK)
        ax.text(r["raw_default_pct"] + 0.05, i, f"toplam %{tr(r['raw_default_pct'], 2)}", va="center", fontsize=9, color=INK)
    ax.set_yticks(s.index, [f"{r['group'].replace('-', '–')}, {r['horizon']} ay" for _, r in s.iterrows()])
    ax.set_xlim(0, s["raw_default_pct"].max() * 1.2)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: "%" + tr(v, 0)))
    ax.set_xlabel("Portföyün yüzdesi (ham tanımla batan)", color=SECOND, fontsize=9)
    top_legend(fig, ax, 2)
    save(fig, "default_status_at_event.png", "Ham tanımla batanların çoğu, 90+ olduğu ay ertelemedeydi", NOTE, top=0.84)


def fig_outcome(t):
    t = t[t["months_after"] == 18].iloc[::-1].reset_index(drop=True)
    parts = [("current_pct", "Güncel", MODEL), ("prepaid_pct", "Erken kapandı", ADJ), ("dq_30_60_pct", "30–60 gün gecikme", FOURTH),
             ("dq_90_plus_pct", "Hâlâ 90+", FIFTH), ("loss_closure_pct", "Zararla kapandı", SIXTH), ("rest_pct", "Diğer / birleştirilen küçük gruplar", "#b8b8b8")]
    t["rest_pct"] = t["other_pct"].fillna(0) + t["pooled_pct"].fillna(0)
    names = {"COVID": "COVID (Nis–Ara 2020)", "Pre-COVID": "COVID öncesi (Mar 2017–Ağu 2018)", "Crisis": "2008 krizi (2008–2010)"}
    fig, ax = plt.subplots(figsize=(11, 4.2), facecolor=SURFACE)
    style(ax)
    ax.grid(False)
    left = np.zeros(len(t))
    for col, label, color in parts:
        v = t[col].fillna(0).to_numpy()
        ax.barh(t.index, v, left=left, height=0.5, color=color, edgecolor=SURFACE, linewidth=2, label=label)
        for i in t.index:
            if v[i] >= 5:
                ax.text(left[i] + v[i] / 2, i, tr(v[i], 0), ha="center", va="center", fontsize=9,
                        color="#ffffff" if color in (MODEL, FIFTH) else INK)
        left += v
    ax.set_yticks(t.index, [f"{names[r['period']]}\n{r['group'].replace('-', '–')}" for _, r in t.iterrows()])
    ax.set_xlim(0, 100)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: "%" + tr(v, 0)))
    top_legend(fig, ax, 6)
    save(fig, "outcome_after_90plus.png", "İlk kez 90+ olan kredilerin 18 ay sonraki durumu (%)",
         "Test sonrası, keşif amaçlı. Pencere: kredinin ilk 90+ ayı. COVID öncesi pencere, izleme COVID'e taşmasın diye Ağustos 2018'de biter. 30'dan az kredili sonuçlar gri dilimde.", top=0.86)


def fig_cohort(t):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), facecolor=SURFACE, sharey=True)
    for ax, g in zip(axes, cp.GROUPS):
        x = t[t["group"] == g].reset_index(drop=True)
        style(ax, 0)
        for col, color, label in (("raw_default_pct", RAW, "Gerçekleşen, ham"), ("adjusted_default_pct", ADJ, "Gerçekleşen, arındırılmış"),
                                  ("predicted_default_pct", MODEL, "Model, gerçek makro")):
            ax.plot(x.index, x[col], "o", ms=8, color=color, mec=SURFACE, mew=1.5, label=label)
        ax.set_xticks(x.index, x["cohort"])
        ax.set_ylim(0)
        ax.set_title(GROUP_TITLE[g], color=INK, fontsize=10, loc="left")
        ax.set_xlabel("Kredinin verildiği yıl", color=SECOND, fontsize=9)
    top_legend(fig, axes[0])
    save(fig, "cohort_default.png", "Kuşak yılına göre 24 aylık birikimli batma", NOTE)


VARIABLE_TR = {SCORE: "Kalibre batma skoru", "issizlik_eyalet": "Eyalet işsizliği", "issizlik_degisim": "İşsizlik değişimi",
               "guncel_ltv": "Güncel LTV", "faiz_farki": "Faiz farkı", "yas": "Kredi yaşı*", "original_interest_rate": "Kredi faizi",
               "original_upb": "Kredi tutarı", "original_loan_term": "Vade", "property_state": "Eyalet",
               "original_combined_loan_to_value_ratio_cltv": "Birleşik LTV (CLTV)", "original_loan_to_value_ratio_ltv": "Başlangıç LTV",
               "mortgage_insurance_type": "Sigorta türü", "mortgage_insurance_percentage": "Sigorta oranı"}


def fig_psi(p):
    p = p[p["group"] == "2013-2019"].assign(month=lambda d: pd.to_datetime(d["month"]))
    top = p[p["month"] >= "2020-03-01"].groupby("variable")["psi"].max().sort_values(ascending=False).index[:12]
    m = p.pivot(index="variable", columns="month", values="psi").loc[top]
    colors = matplotlib.colors.ListedColormap(["#eef2f7", "#84b9f3", "#1757ac"])
    norm = matplotlib.colors.BoundaryNorm([0, *THRESHOLDS, 1e9], 3)
    fig, ax = plt.subplots(figsize=(11.5, 5), facecolor=SURFACE)
    ax.pcolormesh(np.arange(m.shape[1] + 1), np.arange(m.shape[0] + 1), m.to_numpy(), cmap=colors, norm=norm, edgecolors=SURFACE, linewidth=1.5)
    ax.invert_yaxis()
    ax.set_yticks(np.arange(len(top)) + 0.5, [VARIABLE_TR.get(v, v) for v in top])
    ticks = [i for i, c in enumerate(m.columns) if c.month in (1, 7)]
    ax.set_xticks(np.array(ticks) + 0.5, [f"{m.columns[i]:%m.%Y}" for i in ticks])
    ax.axvline(list(m.columns).index(pd.Timestamp("2020-03-01")), color=INK, lw=1.2)
    ax.tick_params(colors=SECOND, labelsize=8.5, length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    handles = [matplotlib.patches.Patch(color=c, label=l) for c, l in zip(colors.colors, ("PSI < 0,10", "0,10–0,25", "≥ 0,25"))]
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.005, 0.945), ncol=3, frameon=False, fontsize=9, labelcolor=SECOND)
    save(fig, "psi_heatmap.png", "Aylık PSI, 2013–2019 kuşakları (referans: 2019)",
         "Dikey çizgi: Mart 2020. En yüksek PSI'li 12 değişken. * Yaş kendiliğinden kayar: veri setinde 2019 4. çeyrekten sonra yeni kredi yok.")


def fig_performance(d):
    d = d.assign(month=pd.to_datetime(d["month"]))
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8), facecolor=SURFACE, sharey=True)
    for ax, g in zip(axes, cp.GROUPS):
        x = d[d["group"] == g]
        style(ax, 1)
        for k, color, label in (("actual_raw", RAW, "Gerçekleşen, ham"), ("actual_adjusted", ADJ, "Gerçekleşen, arındırılmış"),
                                ("predicted_raw", MODEL, "Model, gerçek makro")):
            ax.plot(x["month"], 100 * x[k] / x["loans_adjusted" if "adjusted" in k else "loans_raw"], color=color, lw=2, label=label,
                    marker=None if k == "predicted_raw" else "o", ms=3)
        ax.set_ylim(0)
        ax.set_title(GROUP_TITLE[g], color=INK, fontsize=10, loc="left")
        ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%m.%Y"))
        ax.xaxis.set_major_locator(matplotlib.dates.MonthLocator(bymonth=(1, 7)))
    top_legend(fig, axes[0])
    save(fig, "monthly_default_rate.png", "Aylık batma oranı: model ve gerçekleşen",
         "Test sonrası, keşif amaçlı. O ay riskteki kredilerin yüzdesi; ay ay yeniden hesaplanan tahmin (gerçek makro). Boşluk: 30'dan az batma, gizli.")


def figures():
    plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]
    r = {k: pd.read_csv(cp.REPORTS / f"{k}.csv") for k in ("realized_curves", "predicted_curves", "default_status_at_event",
                                                           "outcome_after_90plus", "breakdown_cohort", "psi_monthly", "monthly_performance")}
    p = r["predicted_curves"]
    real, fixed = p[p["macro"] == "real"], p[p["macro"] == "fixed"]
    fig_curves(r["realized_curves"], real, fixed, "batma", "cumulative_default.png", "Birikimli batma: dondurulmuş model ve gerçekleşen", 1)
    fig_curves(r["realized_curves"], real, fixed, "erken", "cumulative_prepay.png", "Birikimli erken kapanış: dondurulmuş model ve gerçekleşen", 0)
    fig_status(r["default_status_at_event"])
    fig_outcome(r["outcome_after_90plus"])
    fig_cohort(r["breakdown_cohort"])
    fig_psi(r["psi_monthly"])
    fig_performance(r["monthly_performance"])


def main():
    macro, m = pd.read_parquet(cp.COVID_MACRO), cf.model_yukle()
    realized = pd.read_csv(cp.FULL / "realized_curves.csv")
    fixed = pd.read_csv(cf.FIXED)
    predicted, ranks, cohorts, states, channels, paths = [], [], [], [], [], []
    for g in cp.GROUPS:
        d = cf.load_loans(g)
        d["cohort"] = d["ceyrek"].str[:4]
        for name, snap in co.SNAPSHOTS.items():
            pf = d[d[f"in_{name}"]].reset_index(drop=True)
            curve, loan = predicted_chain(g, pf["kredi_id"], snap)
            predicted.append(curve.assign(group=g, portfolio=name))
            ranks.append(ranking(g, d, name, snap))
            if name == "covid":
                cohorts.append(breakdown(pf, loan, "cohort", snap).assign(group=g))
                states.append(breakdown(pf, loan, "property_state", snap).assign(group=g))
                channels.append(macro_channels(pf, macro, m, snap).assign(group=g))
                paths.append(macro_path(pf, macro, snap).assign(group=g))
        print(f"{g} tamam", flush=True)
    predicted = pd.concat(predicted, ignore_index=True)
    level = level_table(realized, predicted, fixed)
    out = {"level_comparison": level, "ranking_auc": pd.concat(ranks), "breakdown_cohort": pd.concat(cohorts),
           "breakdown_state": pd.concat(states), "macro_channels": pd.concat(channels), "macro_path": pd.concat(paths),
           "predicted_curves": pd.concat([predicted.assign(macro="real"), fixed.assign(macro="fixed")])}
    for k, t in out.items():
        t.round(6 if k == "predicted_curves" else 4).to_csv(cp.FULL / f"{k}.csv", index=False)
        if k != "predicted_curves":
            print(f"\n{k}\n" + t.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
