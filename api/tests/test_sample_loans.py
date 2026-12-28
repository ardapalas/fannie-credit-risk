"""frontend/src/domain/sampleLoans.ts: profiller ve rastgele ornek. TypeScript dosyasi Node ile dogrudan calistirilir
(tur silme, ek paket yok; Node yoksa atlanir). Kurallar src/eval/explain_eval.build_pool ile karsilastirilir."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "eval"))
import explain_eval as ev                                               # noqa: E402

from api.domain import kredi as k                                       # noqa: E402
from api.schemas.kredi import KrediGirdisi                              # noqa: E402

MODULE = ROOT / "frontend" / "src" / "domain" / "sampleLoans.ts"
# GET /loans/options'in gercek (toplu) egitim araliklari
FIELD_RANGES = {"kredi_skoru": (587, 814), "faiz": (4.875, 7.375), "tutar": (37000, 417000), "vade": (120, 360), "ltv": (20, 95),
                "cltv": (21, 95), "borc_gelir": (10, 63), "borclu_sayisi": (1, 2), "mi_yuzdesi": (0, 30)}
RANGES = {k.ARALIK_ALANI[f][0]: k.Aralik(*r) for f, r in FIELD_RANGES.items()}
COMBOS = {("SF", "P", "P"), ("SF", "P", "R"), ("CO", "S", "P"), ("PU", "I", "C")}
OPTIONS = {
    "kodlar": {f: [{"kod": c, "ad": n} for c, n in codes.items()] for f, codes in k.KODLAR.items()},
    "eyaletler": k.EYALETLER,
    "egitim_araliklari": {f: {"p01": a, "p99": b} for f, (a, b) in FIELD_RANGES.items()},
    "kombinasyonlar": [{"konut_tipi": a, "oturma_durumu": b, "kredi_amaci": c} for a, b, c in sorted(COMBOS)],
}
SCRIPT = """
const { PROFILES, randomLoan } = await import(process.argv[1]);
const options = JSON.parse(process.argv[2]);
const extreme = (v) => Array.from({ length: 3 }, () => randomLoan(options, () => v));
console.log(JSON.stringify({ profiles: PROFILES, random: Array.from({ length: 500 }, () => randomLoan(options)),
                             extreme: [...extreme(0), ...extreme(1 - 2 ** -53)] }));
"""


@pytest.fixture(scope="module")
def samples():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node yok")
    if int(subprocess.run([node, "--version"], capture_output=True, text=True, check=True).stdout[1:].split(".")[0]) < 24:
        pytest.skip("Node 24+ gerekli (TypeScript tur silme)")
    r = subprocess.run([node, "--input-type=module", "-e", SCRIPT, MODULE.as_uri(), json.dumps(OPTIONS)],
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def assert_clean(loan):
    """Semadan gecer ve gercek uyari kurallari bos doner."""
    g = KrediGirdisi(**loan).model_dump()
    assert k.uyarilar(g, RANGES, COMBOS) == [], loan


def test_profiles_are_valid_and_without_warnings(samples):
    assert [p["id"] for p in samples["profiles"]] == ["low", "medium", "high"]
    assert [p["label"] for p in samples["profiles"]] == ["Düşük risk", "Orta risk", "Yüksek risk"]
    for p in samples["profiles"]:
        assert_clean(p["loan"])


def test_random_loans_are_valid_without_warnings_and_differ(samples):
    loans = samples["random"]
    for g in loans + samples["extreme"]:
        assert_clean(g)
        assert "2005-01" <= g["degerlendirme_ay"] <= "2012-12"
        assert g["issizlik_artis"] == g["ev_fiyati_degisim"] == g["faiz_degisim"] == 0
        assert (g["konut_tipi"], g["oturma_durumu"], g["kredi_amaci"]) in COMBOS
    assert len({json.dumps(g, sort_keys=True) for g in loans}) == len(loans)
    assert {g["degerlendirme_ay"][:4] for g in loans} == {str(y) for y in range(2005, 2013)}
    assert {(g["konut_tipi"], g["oturma_durumu"], g["kredi_amaci"]) for g in loans} == COMBOS


def test_random_rules_match_python_generator(samples):
    """Iki uretici ayni kurallari kullanir: biri degisirse bu test kirilir."""
    ts, py = samples["random"], ev.build_pool(RANGES, COMBOS, "2005-01", "2012-12", n=2000)
    assert set(ts[0]) == set(py[0])
    for loans in (ts, py):
        for g in loans:
            assert g["cltv"] >= g["ltv"] and g["faiz"] * 8 % 1 == 0 and g["tutar"] % 1000 == 0
            assert (g["mi_tipi"] == "yok") == (g["ltv"] <= 80)
            assert g["ltv"] > 80 or g["mi_yuzdesi"] == 0
            assert (g["ortak_borclu_skoru"] is None) == (g["borclu_sayisi"] == 1)
            assert g["ortak_borclu_skoru"] is None or abs(g["ortak_borclu_skoru"] - g["kredi_skoru"]) <= 40
        assert 0.35 < sum(g["borclu_sayisi"] == 2 for g in loans) / len(loans) < 0.55
    for field in ("vade", "mi_tipi", "kanal", "ilk_ev", "borclu_sayisi"):
        assert {g[field] for g in ts} == {g[field] for g in py}, field
    assert {g["eyalet"] for g in ts} <= set(ev.STATES)
