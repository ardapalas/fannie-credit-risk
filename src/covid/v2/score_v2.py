"""model-v2 ile COVID donemi tahminleri. 1. asamanin fonksiyonlari (covid_forecast) yonlendirilmis yollarla calisir.

Kullanim (proje kokunden, prespecified.py'den sonra):
    python src/covid/v2/score_v2.py        # ay ay kaydeder, kaldigi yerden devam eder

Once 'Onceden belirlenen' bolumu ve model-v2 SHA-256'lari denetlenir; degismisse CALISMAZ.
Tohum 42: 1. asamanin butun aylari (2018-03 - 2022-12), iki kusak grubu, sabit makro egrileri dahil.
Tohum 43, 44: yalniz 2013-2019 COVID portfoyunun 24 ayi (kararlilik).
Cikti (git disi, kredi bazinda): data/covid/v2/scores/seed<tohum>/, data/covid/v2/fixed_macro_seed42.csv
"""
import pandas as pd

import v2_paths as vp
import covid_paths as cp
import covid_forecast as cf
import covid_outcomes as co
import prespecified
from validate_v2 import load_model

MAIN_GROUP = "2013-2019"


def scores_dir(seed):
    return vp.DATA / "scores" / f"seed{seed}"


def fixed_path(seed):
    return vp.DATA / f"fixed_macro_seed{seed}.csv"


def score_all(seed, macro):
    for g in cp.GROUPS:
        d = cf.load_loans(g)
        cf.score_path(g, d, macro, load_model(seed))
        cf.fixed_macro(g, d, macro, load_model(seed))


def score_covid_window(seed, macro):
    first, last = (co.SNAPSHOTS["covid"] + pd.DateOffset(months=k) for k in (1, cf.HORIZON))
    d = cf.load_loans(MAIN_GROUP)
    d = d[d["in_covid"]].reset_index(drop=True)
    with cp.redirected(cf, FIRST_SCORED=first), cp.redirected(cp, OBSERVATION_END=last):
        cf.score_path(MAIN_GROUP, d, macro, load_model(seed))


def main():
    prespecified.check()
    macro = pd.read_parquet(cp.COVID_MACRO)
    for seed in vp.SEEDS:
        scores_dir(seed).mkdir(parents=True, exist_ok=True)
        print(f"tohum {seed}", flush=True)
        with cp.redirected(cf, SCORES=scores_dir(seed), FIXED=fixed_path(seed)):
            (score_all if seed == vp.MAIN_SEED else score_covid_window)(seed, macro)


if __name__ == "__main__":
    main()
