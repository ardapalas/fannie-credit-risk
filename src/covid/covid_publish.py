"""Kucuk hucre kurali + yayim: data/covid/full/*.csv (git disi, tam) -> reports/covid/*.csv + sekiller.

Kullanim (proje kokunden, diger COVID betiklerinden sonra; ~10 sn, model calistirmaz):
    python src/covid/covid_publish.py

Kural (2026-12-27): 30'dan az KREDI ya da 30'dan az OLAY (batma, erken kapanis, erteleme, sonuc) iceren hucre gizlenir.
Bos birakmak yetmez; gizlenen sayi yayimlanan digerlerinden cikarilarak bulunabilir. Bu yuzden:
- birikimli egriler: ardisik aylar, aralarinda >= 30 olay olana kadar birlestirilir; yalniz aralik sonu yayimlanir;
- toplami bilinen kirilimlar: gizlenenlerin toplami < 30 ise en kucuk komsu da gizlenir;
- %100'e tamamlanan paylar: kucuk kategoriler >= 30 olana kadar tek "pooled" sutununda birlestirilir;
- COVID oncesi egride yalniz 12. ve 24. ay: aylik izlemeden farki, sonradan eklenen kredilerin az sayidaki batmasidir;
- aylik izleme: egrilerde birlestirilen aylar burada da gizlenir;
- aylik kredi sayilari 100'e yuvarlanir (ardisik farklar aylik olay sayisini verir); oranlar da, payda onlardan geri
  hesaplanamasin diye az ondalikla yazilir;
- ham disindaki tanimlarda olay sayilari 10'a yuvarlanir (tanimlar arasi fark da kucuk bir hucre olabilir); yuzde ve
  tahmin/gercek oranlari bu yuvarlanmis sayidan turetilir, yoksa gercek sayiyi geri verirlerdi.
Modelin tahminleri olay sayisi degildir, gizlenmez.
"""
import numpy as np
import pandas as pd

import covid_paths as cp
from covid_outcomes import HORIZONS, SNAPSHOTS

MIN = cp.MIN_LOANS
EVENTS = {"defaults": "batma", "prepayments": "erken"}       # olay sayisi -> birikimli oran sutunu


def suppress(counts, minimum=MIN, forced=False):
    """Gizlenecek hucreler (bool). Gizlenenlerin toplami da minimum'un altindaysa en kucuk komsular eklenir.
    forced: baska bir nedenle zaten gizli olan hucreler."""
    c = pd.Series(counts).astype(float)
    hidden = pd.Series(((c < minimum) | forced).to_numpy(dtype=bool), index=c.index)
    for i in c[~hidden].sort_values(kind="stable").index:
        if not hidden.any() or c[hidden].sum() >= minimum:
            break
        hidden[i] = True
    return hidden


def suppress_within(counts, keys):
    """suppress, her grup (toplami bilinen kume) icinde ayri."""
    return counts.groupby(keys, group_keys=False).transform(lambda c: suppress(c)).astype(bool)


def month_pools(counts, breaks=HORIZONS, minimum=MIN):
    """Ay -> olay sayisi serisini, her birinde >= minimum olay olan ardisik ay gruplarina boler.
    breaks'teki aylar (12, 24) her zaman bir grubun sonudur; artan aylar onceki gruba katilir."""
    pools, first = [], counts.index[0]
    for b in breaks:
        segment, part = [], []
        for m in range(first, b + 1):
            part.append(m)
            if counts[part].sum() >= minimum:
                segment.append(part)
                part = []
        if part:
            assert segment, f"{first}-{b} aylarinda {minimum}'dan az olay: {b}. ay yayimlanamaz"
            segment[-1] = segment[-1] + part
        pools, first = pools + segment, b + 1
    return pools


def tens(x):
    return 10 * np.floor(np.asarray(x, float) / 10 + 0.5)


def curve_pools(r, count, portfolio):
    if portfolio == "precovid":
        return [list(range(a + 1, b + 1)) for a, b in zip((0, *HORIZONS), HORIZONS)]
    return month_pools(r[count])


def publish_curves(full):
    """Olay sayisi = onceki yayimlanan aydan bu yana. at_risk yazilmaz: ardisik farki aylik olay sayisidir; tam
    hassasiyetli orandan da geri hesaplanabildigi icin oranlar yuvarlanir."""
    out = []
    for (g, p, d), r in full.groupby(["group", "portfolio", "definition"], sort=False):
        r = r.set_index("month")
        t = pd.DataFrame(np.nan, index=r.index, columns=[*EVENTS, *EVENTS.values()])
        for count, rate in EVENTS.items():
            for pool in curve_pools(r, count, p):
                n = r.loc[pool, count].sum()
                assert n >= MIN
                t.loc[pool[-1], [count, rate]] = (n, round(r.loc[pool[-1], rate], 5)) if d == "raw" else (
                    tens(n), round(r.loc[pool[-1], rate], 4))
        out.append(t.reset_index().assign(group=g, portfolio=p, definition=d, loans=int(r["at_risk"].iloc[0])))
    return pd.concat(out, ignore_index=True)


def pooled_months(full, group, portfolio, definition):
    """Egrilerde baska aylarla birlestirilmis takvim aylari (batma)."""
    r = full[(full["group"] == group) & (full["portfolio"] == portfolio) & (full["definition"] == definition)]
    pools = month_pools(r.set_index("month")["defaults"])
    return {SNAPSHOTS[portfolio] + pd.DateOffset(months=m) for p in pools if len(p) > 1 for m in p}


def publish_performance(full, curves):
    out = []
    for g, d in full.assign(month=pd.to_datetime(full["month"])).groupby("group", sort=False):
        d = d.reset_index(drop=True)
        for k in ("raw", "adjusted"):
            pooled = pooled_months(curves, g, "covid", k)
            actual = d[f"actual_{k}"].astype(float)
            hidden = pd.Series(((actual < MIN) | d["month"].isin(list(pooled))).to_numpy(dtype=bool), index=d.index)
            # Toplami baska yerden bilinen pencereler: 2019 (beklenen/tahmin orani), COVID oncesi egrinin 13-24. aylari
            start = SNAPSHOTS["precovid"]
            for a, b in (("2019-01-01", "2019-12-01"), (start + pd.DateOffset(months=13), start + pd.DateOffset(months=24))):
                w = d["month"].between(pd.Timestamp(a), pd.Timestamp(b))
                hidden = hidden.where(~w, suppress(actual[w], forced=hidden[w]).reindex(d.index, fill_value=False))
            d[f"actual_{k}"] = (actual if k == "raw" else pd.Series(tens(actual), index=d.index)).mask(hidden)
            d[f"loans_{k}"] = d[f"loans_{k}"].round(-2).astype(int)
        assert (d[["dq30_pct", "dq90_pct"]].min(axis=1) / 100 * d["loans_raw"]).min() >= MIN
        d[["dq30_pct", "dq90_pct"]] = d[["dq30_pct", "dq90_pct"]].round(2)
        out.append(d)
    return pd.concat(out, ignore_index=True)


OUTCOMES = ["current", "dq_30_60", "dq_90_plus", "prepaid", "loss_closure", "other"]
PARTNERS = ["other", "dq_30_60", "dq_90_plus"]          # birlestirmeye katilma sirasi


def publish_outcome(full):
    """Kucuk sonuc kategorileri tek 'pooled' hucresinde; hangi kategoriler oldugu yazilir."""
    t = full.copy()
    t[["pooled_pct", "pooled_categories"]] = np.nan, ""
    t["pooled_categories"] = t["pooled_categories"].astype(object)
    for i, r in full.iterrows():
        n = {o: round(r[f"{o}_pct"] * r["loans"] / 100) for o in OUTCOMES}
        small = [o for o in OUTCOMES if n[o] < MIN]
        for o in PARTNERS:
            if small and sum(n[s] for s in small) < MIN and o not in small:
                small.append(o)
        if small:
            total = sum(n[s] for s in small)
            assert total >= MIN
            t.loc[i, "pooled_pct"], t.loc[i, "pooled_categories"] = 100 * total / r["loans"], "+".join(sorted(small))
            t.loc[i, [f"{s}_pct" for s in small]] = np.nan
        if r["current_with_C_pct"] * r["loans"] / 100 < MIN:
            t.loc[i, "current_with_C_pct"] = np.nan
    # Tam payda ile egrinin ayni aylardaki toplaminin farki = 90+ olmadan zararla kapananlar (birkac kredi)
    t["loans"] = full["loans"].round(-2).astype(int)
    shares = [c for c in t.columns if c.endswith("_pct")]
    t[shares] = t[shares].round(1)
    return t


def publish_breakdown(full):
    """Eyalet / kusak: grup toplami yayimlandigi icin tamamlayici gizleme de uygulanir."""
    t = full.copy()
    for pct, ratio in (("raw_default_pct", "ratio_raw"), ("adjusted_default_pct", "ratio_adjusted"), ("realized_prepay_pct", None)):
        n = (full[pct] * full["loans"] / 100).round()
        hidden = suppress_within(n, full["group"])
        if pct == "adjusted_default_pct":
            t[pct] = (100 * tens(n) / full["loans"]).round(4)
            t[ratio] = (full["predicted_default_pct"] / t[pct].where(t[pct] > 0)).round(2)
        t.loc[hidden, [pct] + ([ratio] if ratio else [])] = np.nan
    return t


def publish_assistance(full):
    """Olay paylari: < 30 kredi (sifir dahil) gizli. Alan dolulugu olay degil: tamamen bos/dolu yazilir, 1-29 gizli."""
    t = full.copy()
    for c in ("forbearance_pct", "covid_deferral_pct", "dq90_pct"):
        n = (full[c] * full["loans"] / 100).round()
        t.loc[suppress_within(n, [full["group"], full["month"]]), c] = np.nan
    for c in ("field102_filled", "field106_filled", "field83_filled"):
        n = (full[c] * full["loans"] / 100).round()
        rare = np.minimum(n, full["loans"] - n)
        t.loc[(rare > 0) & (rare < MIN), c] = np.nan
    t["loans"] = full["loans"].round(-2).astype(int)
    shares = [c for c in t.columns if c.endswith(("_pct", "_filled"))]
    t[shares] = t[shares].round(1)
    return t


def publish_level(full):
    assert (full["realized_pct"] * full["loans"] / 100).min() >= MIN
    t, other = full.copy(), full["definition"] != "raw"
    x = full[other]
    realized = 100 * tens((x["realized_pct"] * x["loans"] / 100).round()) / x["loans"]
    t.loc[other, "realized_pct"] = realized.round(4)
    for ratio, predicted in (("ratio_real_macro", "predicted_real_macro_pct"), ("ratio_fixed_macro", "predicted_fixed_macro_pct")):
        t.loc[other, ratio] = (x[predicted] / realized).round(4)
    return t


def publish_ranking(full):
    assert full["events"].min() >= MIN
    t, other = full.copy(), full["definition"] != "raw"
    t.loc[other, "events"] = tens(full.loc[other, "events"]).astype(int)
    t["loan_months"] = full["loan_months"].round(-3)
    return t


def publish_puerto_rico(full):
    """Aralik 2017 ve pencerenin diger aylari toplu: aylarin tek tek batma sayisi 30'un altinda."""
    x = full.assign(defaults=(full["default_pct"] * full["loans"] / 100).round(),
                    period=np.where(full["month"] == "2017-12", "2017-12", "2017-07..2018-08 (2017-12 haric)"))
    t = x.groupby("period", sort=False).agg(unemployment_min=("us_unemployment", "min"), unemployment_max=("us_unemployment", "max"),
                                            loan_months=("loans", "sum"), defaults=("defaults", "sum")).reset_index()
    assert t["defaults"].min() >= MIN
    return t.assign(monthly_default_pct=(100 * t["defaults"] / t["loan_months"]).round(3))


def check_events(t, columns):
    assert t[columns].min().min() >= MIN
    return t


AS_IS = ["data_quarters", "macro_revision", "macro_channels", "macro_path", "predicted_curves", "psi_monthly", "psi_crossings",
         "puerto_rico_effect"]                           # olay sayisi ya da orani icermez


def publish():
    f = {p.stem: pd.read_csv(p) for p in sorted(cp.FULL.glob("*.csv"))}
    out = {k: f[k] for k in AS_IS}
    out["level_comparison"] = publish_level(f["level_comparison"])
    out["ranking_auc"] = publish_ranking(f["ranking_auc"])
    out["default_status_at_event"] = check_events(f["default_status_at_event"], ["raw_defaults", "F_or_C", "neither"]).round(
        {"ever_assisted_by_2022_12_pct": 1})
    out["realized_curves"] = publish_curves(f["realized_curves"])
    out["monthly_performance"] = publish_performance(f["monthly_performance"], f["realized_curves"])
    out["outcome_after_90plus"] = publish_outcome(f["outcome_after_90plus"])
    out["breakdown_cohort"] = publish_breakdown(f["breakdown_cohort"])
    out["breakdown_state"] = publish_breakdown(f["breakdown_state"])
    out["assistance_fill"] = publish_assistance(f["assistance_fill"])
    out["puerto_rico_check"] = publish_puerto_rico(f["puerto_rico_check"])
    assert set(out) == set(f), set(out) ^ set(f)         # yeni tablo kuralsiz yayimlanamaz
    cp.REPORTS.mkdir(parents=True, exist_ok=True)
    for k, t in out.items():
        t.to_csv(cp.REPORTS / f"{k}.csv", index=False)
        print(f"{k}: {len(t)} satir, bos hucre {int(f[k].isna().sum().sum())} -> {int(t.isna().sum().sum())}")


if __name__ == "__main__":
    from covid_report import figures
    publish()
    figures()
