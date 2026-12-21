"""src/eval/explain_eval.py: havuz, seçim, maliyet, metrikler, etiketleme ve uçtan uca küçük çalıştırma.
Gerçek OpenAI ÇAĞRILMAZ (sahte LLM); model sahte, veri sentetik (conftest)."""
import csv
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "eval"))
import explain_eval as ev                                               # noqa: E402

from api.domain import explain as x                                     # noqa: E402
from api.domain.kredi import Aralik                                     # noqa: E402
from api.schemas.kredi import KrediGirdisi                              # noqa: E402

RANGES = {
    "borrower_credit_score_at_origination": Aralik(620, 810), "original_interest_rate": Aralik(4.25, 8.125),
    "original_upb": Aralik(50_000, 500_000), "original_loan_term": Aralik(180, 360),
    "original_loan_to_value_ratio_ltv": Aralik(30, 97), "original_combined_loan_to_value_ratio_cltv": Aralik(30, 100),
    "debt_to_income_dti": Aralik(12, 50), "number_of_borrowers": Aralik(1, 2),
    "mortgage_insurance_percentage": Aralik(6, 35),
}
COMBOS = {("SF", "P", "P"), ("CO", "P", "R"), ("PU", "I", "C")}


def test_havuz_sabit_tohum_gecerli_ve_aralikta():
    a = ev.build_pool(RANGES, COMBOS, "2005-01", "2020-02", n=200)
    assert a == ev.build_pool(RANGES, COMBOS, "2005-01", "2020-02", n=200)         # tekrarlanabilir
    assert a != ev.build_pool(RANGES, COMBOS, "2005-01", "2020-02", n=200, seed=7)
    for g in a:
        KrediGirdisi(**g)                                                    # şemayı geçer
        assert 620 <= g["kredi_skoru"] <= 810 and 30 <= g["ltv"] <= 97 and g["cltv"] >= g["ltv"]
        assert (g["konut_tipi"], g["oturma_durumu"], g["kredi_amaci"]) in COMBOS
        assert (g["mi_tipi"] == "yok") == (g["ltv"] <= 80)
        assert g["eyalet"] not in ("GU", "VI")
    shocked = sum(x.is_shocked(g) for g in a)
    assert 60 < shocked < 140                                                # ~yarısı şoklu


def test_secim_dilim_basina_4():
    pds = [i / 1000 for i in range(1000)]
    chosen = ev.select_loans(pds)
    assert len(chosen) == 40 and chosen == ev.select_loans(pds)
    deciles = [i // 100 for i in chosen]
    assert all(deciles.count(d) == 4 for d in range(10))


def test_maliyet_tahmini_tekrarla_olceklenir():
    one, three = ev.estimate_cost(["x" * 700] * 40, 1), ev.estimate_cost(["x" * 700] * 40, 3)
    assert one.calls == 80 and three.calls == 240
    assert three.input_tokens == 3 * one.input_tokens and three.usd_high == pytest.approx(3 * one.usd_high)
    assert 0 < one.usd_low < one.usd_high


def _row(**kw):
    base = {"numbers_total": 4, "numbers_matched": 4, "factors_total": 3, "factors_correct": 3, "coverage": 3,
            "coverage_of": 3, "comparison_ok": True, "passed": True, "causal": False, "values_written": True}
    return {**base, **kw}


def test_ozet_ve_toplama():
    s = ev.summarize([_row(), _row(numbers_matched=3, passed=False, causal=True), {"error": "llm_no_answer"}])
    assert s["number_accuracy"] == pytest.approx(7 / 8) and s["faulty_rate"] == 0.5
    assert s["causal_rate"] == 0.5 and s["error_rate"] == pytest.approx(1 / 3) and s["top3_coverage"] == 1
    table = ev.aggregate({"constrained": [s, ev.summarize([_row()])], "unconstrained": [s]})
    r = next(t for t in table if t["mode"] == "constrained" and t["metric"] == "faulty_rate")
    assert r["mean"] == 0.25 and r["std"] == pytest.approx(math.sqrt(0.125)) and r["repeats"] == 2
    u = next(t for t in table if t["mode"] == "unconstrained" and t["metric"] == "faulty_rate")
    assert math.isnan(u["std"])                                                # tek tekrarda std yok


def test_etiketleme_ve_puanlama():
    raw = [{"mode": "unconstrained", "repeat": 0, "loan": i, "text": f"not {i}", "claims": "a:artiriyor",
            "top": ["a", "b"]} for i in range(20)] + [{"mode": "constrained", "repeat": 0, "loan": 0, "text": "k"}]
    rows = ev.labeling_rows(raw)
    assert len(rows) == 15 and all(r["correct_factors"] == "" for r in rows)
    assert all(r["note_id"].endswith("-0") for r in rows) and rows == ev.labeling_rows(raw)
    rows[0]["correct_factors"] = "a:artiriyor"                                  # birebir doğru
    rows[1]["correct_factors"] = "a:artiriyor;b:azaltiyor"                      # eşleştirici b'yi kaçırdı
    s = ev.score_labels(rows)
    assert s["labeled"] == 2 and s["exact_match"] == 0.5 and s["precision"] == 1.0 and s["recall"] == pytest.approx(2 / 3)


class FakeLlm:
    """Kısıtlı modda şemaya uyan not, kısıtsız modda serbest metin; paketteki kıyas cümlesini kopyalar."""

    def __init__(self):
        self.calls = 0

    def _note(self, messages):
        text = messages[0]["content"]
        sentence = next(line.split("): ", 1)[1] for line in text.splitlines() if line.startswith("- KIYAS"))
        return f"Batma olasılığı paketteki gibi. {sentence} Kredi skoru riski azaltıyor."

    def parse(self, instructions, messages, text_format):
        self.calls += 1
        top = [line.split("|")[0].removeprefix("- kod=").strip() for line in messages[0]["content"].splitlines()
               if line.startswith("- kod=")]
        return text_format.model_validate({"metin": self._note(messages),
                                           "etkenler": [{"ozellik_kodu": top[0], "yon": "azaltiyor"}]})

    def text(self, instructions, messages):
        self.calls += 1
        return self._note(messages)


def test_uctan_uca_sahte_llm(sahte_model, istemci, tmp_path):
    """Sentetik DB + sahte model + sahte LLM: 3 kredi × 2 mod × 2 tekrar; rapor ve etiketleme dosyası yazılır."""
    from api.integration.db.repository import DagilimDeposu, MakroDeposu
    from api.integration.db.session import oturum_al
    from api.main import app
    from api.service.kredi_servisi import DegerlendirmeServisi
    from api.tests.conftest import TIPIK_KREDI

    session = next(app.dependency_overrides[oturum_al]())               # istemci fixture'ının sentetik DB'si
    evaluation = DegerlendirmeServisi(sahte_model, MakroDeposu(session), DagilimDeposu(session))
    reference = SimpleNamespace(get=lambda: x.Reference(0.0254, 32, 688_611))
    loans = [KrediGirdisi(**g).model_dump() for g in            # şema varsayılanları doldurulur (prepare gibi)
             (TIPIK_KREDI, {**TIPIK_KREDI, "ev_fiyati_degisim": -10}, {**TIPIK_KREDI, "kredi_skoru": 650})]
    llm = FakeLlm()
    table = ev.run(llm, evaluation, reference, loans, repeats=2, local=tmp_path / "local",
                   tables_dir=tmp_path / "tables", model="sahte")
    assert llm.calls == 3 * 2 * 2
    by = {(r["mode"], r["metric"]): r for r in table}
    assert by[("constrained", "comparison_rate")]["mean"] == 1.0                 # kıyas cümlesi birebir
    assert by[("constrained", "error_rate")]["mean"] == 0.0
    assert by[("constrained", "values_written_rate")]["mean"] == 0.0             # değer yazılmadı -> yakalandı
    assert (tmp_path / "tables" / "explain_eval.csv").exists()
    md = (tmp_path / "tables" / "explain_eval.md").read_text(encoding="utf-8")
    assert "| kıyas cümlesi birebir (oran) | 100,0 ± 0,0 |" in md
    with open(tmp_path / "local" / "labeling.csv", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3 and rows[0]["matcher_factors"].startswith("borrower_credit_score_at_origination")
    assert list((tmp_path / "local").glob("raw_*.jsonl"))
    csv_text = (tmp_path / "tables" / "explain_eval.csv").read_text(encoding="utf-8")
    assert "kredi_skoru" not in csv_text and "metin" not in csv_text           # tabloda kredi/metin yok
