"""model-v2 deneyinin (egitim penceresi) yollari, bolmesi ve tohumlari. Test sonrasi, kesif amacli.

Mevcut kod ve veri DEGISMEZ: src/data, src/model ve src/covid import edilir; data/processed ve data/covid salt okunur.
"""
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # src/covid
import covid_paths as cp                                         # noqa: E402  (src/data ve src/model yolunu ekler)

DATA = cp.COVID / "v2"
RAW = DATA / "raw"                          # kesimde kesilmis, erteleme alanlari cikarilmis ham parquet (2005-2017)
TRAINING_SET = DATA / "training_set.parquet"
MODELS = cp.ROOT / "models" / "covid" / "v2"
REPORTS = cp.ROOT / "reports" / "covid" / "v2"

CUTOFF = pd.Timestamp("2020-02-01")         # model-v1 ile ayni; bu ay DAHIL, sonrasi yok
TRAIN_YEARS = range(2005, 2017)
VALID_YEAR = 2017
ALL_YEARS = range(2005, 2018)               # 2018-2019 kusaklari hic acilmaz
OLD_YEARS = range(2005, 2013)               # mevcut egitim_seti.parquet'te de var: karsilastirma icin
SEEDS = (42, 43, 44)                        # 42 ana sonuc; digerleri yalniz kararlilik
MAIN_SEED = SEEDS[0]

# Alan 102, 106, 107, 108, 109: COVID ertelemeleri. Kesilmis dosyaya hic yazilmaz.
ASSISTANCE = ["borrower_assistance_plan", "alternative_delinquency_resolution", "alternative_delinquency_resolution_count",
              "total_deferral_amount", "payment_deferral_modification_event_indicator"]


def quarters(years):
    return [f"{y}Q{q}" for y in years for q in (1, 2, 3, 4)]


def model_path(seed):
    return MODELS / f"lgbm_v2_seed{seed}.joblib"
