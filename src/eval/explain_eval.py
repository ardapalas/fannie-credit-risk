"""Risk notu (POST /loans/explain) değerlendirmesi: SENTETİK kredilerde iki mod (kısıtlı / kısıtsız) karşılaştırması.

Fannie verisinden kredi KULLANILMAZ. Krediler egitim_aralik (%1-%99) aralıklarından, geçerli kodlardan ve
eğitimde >=30 kredide görülen konut tipi × oturma × amaç kombinasyonlarından sabit tohumla üretilir; dondurulmuş
modelle (LLM'siz) değerlendirilir; 36. ay birikimli batmanın onda birlik dilimlerinden 4'er = 40 kredi seçilir.

Kullanım (proje kökünden):
    python src/eval/explain_eval.py --dry-run [--repeats 1]   # havuz + seçim + çağrı sayısı ve maliyet (LLM YOK)
    python src/eval/explain_eval.py --run --repeats 1          # GERÇEK OpenAI çağrıları (kullanıcı onayıyla)
    python src/eval/explain_eval.py --score-labels             # elle etiketleme sonrası eşleştirici doğruluğu

Model ve fiyat (resmi OpenAI dokümanı, 2026-12-21'de kontrol edildi):
- https://developers.openai.com/api/docs/models/gpt-6.1-terra : girdi $1,00 / önbellekli $0,05 / çıktı $5,00
  (1M token; 272K altı). Akıl yürütme modeli: reasoning.effort none|low|medium (varsayılan)|high|xhigh|max.
- https://developers.openai.com/api/docs/guides/reasoning : akıl yürütme tokenları ÇIKTI olarak ücretlenir.
- https://developers.openai.com/api/docs/guides/latest-model?model=gpt-6-astra : "When reasoning effort is not
  `none`, remove `temperature`, `top_p`" -> varsayılan effort'ta temperature DESTEKLENMEZ. İstemci (client.py)
  temperature/effort göndermez; değerlendirme üretimle aynı ayarı ölçer (varsayılan medium, örnekleme sabit
  değil). Bu yüzden tekrar sayısı (--repeats) ile ortalama ve standart sapma raporlanır.

Çıktılar:
- reports/tables/explain_eval.csv ve .md: yalnız TOPLU metrikler (paylaşılabilir; kredi satırı yok).
- data/eval/explain/ (git dışı): seçilen sentetik krediler, ham LLM çıktıları, etiketleme dosyası.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.domain import explain as x                                  # noqa: E402
from api.domain import kredi as k                                    # noqa: E402
from api.domain.verification import factors_from_text                # noqa: E402

SEED = 42
POOL_SIZE = 2_000
PER_DECILE = 4                      # 10 dilim × 4 = 40 kredi
LABEL_NOTES = 15                    # elle etiketlenecek kısıtsız not sayısı
MODES = ("constrained", "unconstrained")

# Fiyat (USD / 1M token) — kaynak modül docstring'inde
PRICE_INPUT = 1.00
PRICE_OUTPUT = 5.00
# Tahmin varsayımları: token ~ karakter / 3,5 (Türkçe metin İngilizceden fazla token tutar); görünür çıktı
# ~350 token (not + kısıtlı modda JSON); akıl yürütme (medium) 300–1.500 token arası varsayılır.
CHARS_PER_TOKEN = 3.5
VISIBLE_OUTPUT_TOKENS = 350
REASONING_TOKENS = (300, 1_500)

TABLES = ROOT / "reports" / "tables"
LOCAL = ROOT / "data" / "eval" / "explain"

# Sentetik havuzun şok seçenekleri (stres ızgarasıyla aynı değerler); yarısı şoksuz
SHOCKS = {"issizlik_artis": (0, 2, 4, 6), "ev_fiyati_degisim": (0, -10, -20, -30), "faiz_degisim": (-1, 0, 1)}
STATES = [s for s in k.EYALETLER if s not in ("GU", "VI")]          # küçük bölgeler: haritada da yok


# --- havuz ve seçim ----------------------------------------------------------------------------------

def _uniform(rng: np.random.Generator, ranges: dict, feature: str, digits: int) -> float:
    a = ranges[feature]
    return round(float(rng.uniform(a.p01, a.p99)), digits)


def _months(first: str, last: str) -> list[str]:
    return [p.strftime("%Y-%m") for p in pd.period_range(first, last, freq="M")]


def build_pool(ranges: dict, combos: set[tuple[str, str, str]], first_month: str, last_month: str,
               n: int = POOL_SIZE, seed: int = SEED) -> list[dict]:
    """Sabit tohumlu sentetik kredi havuzu (KrediGirdisi alanları). Sayısallar egitim_aralik p01–p99 içinde."""
    rng = np.random.default_rng(seed)
    months = _months(first_month, last_month)
    combo_list = sorted(combos)
    pool = []
    for _ in range(n):
        borrowers = 2 if rng.random() < 0.45 else 1
        score = int(_uniform(rng, ranges, "borrower_credit_score_at_origination", 0))
        ltv = _uniform(rng, ranges, "original_loan_to_value_ratio_ltv", 0)
        cltv = max(ltv, _uniform(rng, ranges, "original_combined_loan_to_value_ratio_cltv", 0))
        insured = ltv > 80
        housing, occupancy, purpose = combo_list[rng.integers(len(combo_list))]
        shocked = rng.random() < 0.5
        loan = {
            "kredi_skoru": score,
            "ortak_borclu_skoru": int(np.clip(score + rng.integers(-40, 41), 300, 850)) if borrowers == 2 else None,
            "borclu_sayisi": borrowers,
            "borc_gelir": _uniform(rng, ranges, "debt_to_income_dti", 0),
            "ilk_ev": str(rng.choice(sorted(k.KODLAR["ilk_ev"]))),
            "faiz": round(_uniform(rng, ranges, "original_interest_rate", 3) * 8) / 8,     # 1/8 puan adımı
            "tutar": round(_uniform(rng, ranges, "original_upb", 0), -3),
            "vade": int(rng.choice([180, 240, 360])),
            "ltv": ltv,
            "cltv": cltv,
            "kredi_amaci": purpose,
            "kanal": str(rng.choice(sorted(k.KODLAR["kanal"]))),
            "mi_yuzdesi": _uniform(rng, ranges, "mortgage_insurance_percentage", 0) if insured else 0,
            "mi_tipi": str(rng.choice(["1", "2"])) if insured else "yok",
            "eyalet": str(rng.choice(STATES)),
            "konut_tipi": housing,
            "oturma_durumu": occupancy,
            "degerlendirme_ay": months[rng.integers(len(months))],
            **{key: (float(rng.choice(values)) if shocked else 0.0) for key, values in SHOCKS.items()},
        }
        pool.append(loan)
    return pool


def select_loans(pds: list[float], per_decile: int = PER_DECILE, seed: int = SEED) -> list[int]:
    """36. ay batmanın onda birlik dilimlerinin her birinden per_decile kredi (havuz sırası, sabit tohum)."""
    rng = np.random.default_rng(seed + 1)
    deciles = pd.qcut(pd.Series(pds), 10, labels=False, duplicates="drop")
    chosen = []
    for d in sorted(deciles.unique()):
        members = sorted(deciles.index[deciles == d])
        chosen += sorted(int(i) for i in rng.choice(members, size=min(per_decile, len(members)), replace=False))
    return chosen


# --- maliyet ------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class CostEstimate:
    calls: int
    input_tokens: int
    output_tokens_low: int
    output_tokens_high: int

    @property
    def usd_low(self) -> float:
        return (self.input_tokens * PRICE_INPUT + self.output_tokens_low * PRICE_OUTPUT) / 1e6

    @property
    def usd_high(self) -> float:
        return (self.input_tokens * PRICE_INPUT + self.output_tokens_high * PRICE_OUTPUT) / 1e6


def estimate_cost(package_texts: list[str], repeats: int, modes: tuple[str, ...] = MODES) -> CostEstimate:
    """Çağrı başına girdi = talimat + paket (+ kısıtlı modda JSON şeması ~250 token)."""
    calls = len(package_texts) * len(modes) * repeats
    input_tokens = 0
    for mode in modes:
        constrained = mode == "constrained"
        instr = len(x.instructions(constrained, k.ACIKLAMA_AYI))
        schema = 250 if constrained else 0
        input_tokens += sum(int((instr + len(t)) / CHARS_PER_TOKEN) + schema for t in package_texts) * repeats
    low = calls * (VISIBLE_OUTPUT_TOKENS + REASONING_TOKENS[0])
    high = calls * (VISIBLE_OUTPUT_TOKENS + REASONING_TOKENS[1])
    return CostEstimate(calls, input_tokens, low, high)


# --- not başına ölçümler ve toplama ---------------------------------------------------------------------

def note_metrics(result) -> dict:
    """ExplainService.explain() sonucundan tek notun ölçümleri (rozeti ETKİLEMEYEN metrikler dahil)."""
    v = result.verification
    return {
        "numbers_total": v.numbers.total, "numbers_matched": v.numbers.matched,
        "factors_total": v.factors.total, "factors_correct": v.factors.correct,
        "coverage": v.coverage, "coverage_of": v.coverage_of,
        "comparison_ok": v.phrases_passed,
        "passed": v.passed,
        "causal": bool(x.causal_language(result.text)),
        "values_written": not x.factor_values_written(result.text, result.claims, result.package),
    }


METRICS = {
    "number_accuracy": "sayı doğruluğu (eşleşen / tüm sayılar)",
    "factor_fidelity": "etken sadakati (doğru / anılan etken)",
    "top3_coverage": "ilk 3 kapsama (ortalama anılan / 3)",
    "comparison_rate": "kıyas cümlesi birebir (oran)",
    "faulty_rate": "hatalı not oranı (doğrulama geçmedi)",
    "causal_rate": "nedensellik dili içeren not oranı",
    "values_written_rate": "etken değerleri yazılmış not oranı",
    "error_rate": "LLM hatası / cevapsız çağrı oranı",
}


def summarize(rows: list[dict]) -> dict:
    """Bir mod × tekrar için metrikler. rows: note_metrics sözlükleri; LLM hatası {'error': ...}."""
    ok = [r for r in rows if "error" not in r]
    n = len(ok)

    def ratio(a, b):
        return a / b if b else float("nan")

    return {
        "number_accuracy": ratio(sum(r["numbers_matched"] for r in ok), sum(r["numbers_total"] for r in ok)),
        "factor_fidelity": ratio(sum(r["factors_correct"] for r in ok), sum(r["factors_total"] for r in ok)),
        "top3_coverage": ratio(sum(r["coverage"] for r in ok), sum(r["coverage_of"] for r in ok)),
        "comparison_rate": ratio(sum(r["comparison_ok"] for r in ok), n),
        "faulty_rate": ratio(sum(not r["passed"] for r in ok), n),
        "causal_rate": ratio(sum(r["causal"] for r in ok), n),
        "values_written_rate": ratio(sum(r["values_written"] for r in ok), n),
        "error_rate": ratio(len(rows) - n, len(rows)),
    }


def aggregate(per_repeat: dict[str, list[dict]]) -> list[dict]:
    """{mod: [tekrar özetleri]} -> tablo satırları (ortalama; tekrar > 1 ise standart sapma)."""
    out = []
    for mode, summaries in per_repeat.items():
        for metric in METRICS:
            values = [s[metric] for s in summaries if not np.isnan(s[metric])]
            out.append({"mode": mode, "metric": metric, "mean": statistics.fmean(values) if values else float("nan"),
                        "std": statistics.stdev(values) if len(values) > 1 else float("nan"),
                        "repeats": len(summaries)})
    return out


def write_report(table: list[dict], loans: int, repeats: int, model: str, tables_dir: Path = TABLES) -> None:
    tables_dir.mkdir(parents=True, exist_ok=True)
    with open(tables_dir / "explain_eval.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["mode", "metric", "mean", "std", "repeats"])
        w.writeheader()
        w.writerows({**r, "mean": f"{r['mean']:.4f}", "std": "" if np.isnan(r["std"]) else f"{r['std']:.4f}"}
                    for r in table)
    by = {(r["mode"], r["metric"]): r for r in table}

    def cell(r):
        if np.isnan(r["mean"]):
            return "–"
        s = f"{100 * r['mean']:.1f}".replace(".", ",")
        return s + (f" ± {100 * r['std']:.1f}".replace(".", ",") if not np.isnan(r["std"]) else "")

    lines = [f"# Risk notu değerlendirmesi ({model})", "",
             f"{loans} sentetik kredi (36 ay batma onda birlik dilimlerinden 4'er), iki mod, {repeats} tekrar. "
             "Değerler yüzde; tekrar > 1 ise ortalama ± standart sapma (tekrarlar arası).", "",
             "| metrik | kısıtlı (enum şema) | kısıtsız (serbest metin) |", "|---|---|---|"]
    for metric, label in METRICS.items():
        lines.append(f"| {label} | {cell(by[('constrained', metric)])} | {cell(by[('unconstrained', metric)])} |")
    lines += ["", "Kısıtsız modda etkenler metinden sezgisel eşleştiriciyle çıkarılır; eşleştiricinin doğruluğu "
              "elle etiketlenen 15 notla ayrıca ölçülür (explain_eval_matcher.md).",
              "Nedensellik ve etken değeri metrikleri ölçüm içindir, arayüzdeki doğrulama rozetini etkilemez."]
    (tables_dir / "explain_eval.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# --- elle etiketleme ---------------------------------------------------------------------------------------

LABEL_COLUMNS = ["note_id", "metin", "candidate_factors", "matcher_factors", "correct_factors"]


def _claims_text(claims) -> str:
    return ";".join(f"{c.code}:{c.direction}" for c in claims)


def labeling_rows(raw: list[dict], n: int = LABEL_NOTES, seed: int = SEED) -> list[dict]:
    """Kısıtsız moddan (ilk tekrar) n not; 'correct_factors' boş: elle 'kod:yon;kod:yon' biçiminde doldurulur."""
    pool = [r for r in raw if r["mode"] == "unconstrained" and r["repeat"] == 0 and "text" in r]
    rng = np.random.default_rng(seed + 2)
    picked = sorted(rng.choice(len(pool), size=min(n, len(pool)), replace=False)) if pool else []
    return [{"note_id": f"{pool[i]['loan']}-{pool[i]['repeat']}", "metin": pool[i]["text"],
             "candidate_factors": ";".join(pool[i]["top"]), "matcher_factors": pool[i]["claims"],
             "correct_factors": ""} for i in picked]


def _pairs(cell: str) -> set[tuple[str, str]]:
    return {tuple(p.strip().split(":", 1)) for p in cell.split(";") if ":" in p}


def score_labels(rows: list[dict]) -> dict:
    """Etiketlenmiş satırlar -> eşleştirici doğruluğu ((kod, yön) çiftleri üzerinden)."""
    labeled = [r for r in rows if r["correct_factors"].strip()]
    tp = fp = fn = exact = 0
    for r in labeled:
        found, truth = _pairs(r["matcher_factors"]), _pairs(r["correct_factors"])
        tp += len(found & truth)
        fp += len(found - truth)
        fn += len(truth - found)
        exact += found == truth
    precision = tp / (tp + fp) if tp + fp else float("nan")
    recall = tp / (tp + fn) if tp + fn else float("nan")
    return {"labeled": len(labeled), "exact_match": exact / len(labeled) if labeled else float("nan"),
            "precision": precision, "recall": recall}


# --- çalıştırma -------------------------------------------------------------------------------------------

def _services():
    """Gerçek DB + dondurulmuş model (API'nin kullandığı sınıflar; kod kopyalanmaz)."""
    from api.config import ayarlari_al
    from api.integration.db.repository import DagilimDeposu, KusakDeposu, MakroDeposu, VintageDeposu
    from api.integration.db.session import OturumYap
    from api.integration.model.kredi_modeli import KrediModeli
    from api.service.explain_service import PortfolioReference
    from api.service.kredi_servisi import DegerlendirmeServisi

    settings = ayarlari_al()
    session = OturumYap()
    evaluation = DegerlendirmeServisi(KrediModeli(settings.model_dizini), MakroDeposu(session), DagilimDeposu(session))
    reference = PortfolioReference(VintageDeposu(session), KusakDeposu(session))
    return settings, evaluation, reference


def prepare(evaluation, reference, pool_size: int = POOL_SIZE) -> tuple[list[dict], list[x.Package]]:
    """Havuz -> değerlendirme (LLM'siz) -> 40 kredi ve paketleri."""
    from api.schemas.kredi import KrediGirdisi

    dagilim = evaluation.dagilim_depo
    first, last = evaluation.makro_aylari()
    pool = [KrediGirdisi(**g).model_dump() for g in build_pool(dagilim.araliklar(), dagilim.kombinasyonlar(),
                                                               first, last, pool_size)]
    started = time.perf_counter()
    evaluated = [evaluation.degerlendir(g) for g in pool]
    print(f"havuz: {len(pool)} sentetik kredi değerlendirildi ({time.perf_counter() - started:.0f} sn)")
    pds = [next(o["batma"] for o in e["egri"] if o["ay"] == x.HORIZON) for e in evaluated]
    chosen = select_loans(pds)
    ref = reference.get()
    packages = [x.build_package(evaluated[i], ref) for i in chosen]
    loans = [pool[i] for i in chosen]
    q = np.percentile([pds[i] for i in chosen], [0, 50, 100])
    print(f"seçilen: {len(loans)} kredi; 36 ay batma min %{100 * q[0]:.2f} / ortanca %{100 * q[1]:.2f} / "
          f"en çok %{100 * q[2]:.2f}; şoklu {sum(x.is_shocked(g) for g in loans)}")
    return loans, packages


def print_cost(packages: list[x.Package], model: str) -> None:
    texts = [p.text for p in packages]
    print(f"model: {model}  fiyat: girdi ${PRICE_INPUT:.2f} / çıktı ${PRICE_OUTPUT:.2f} (1M token)")
    for repeats in (1, 3):
        c = estimate_cost(texts, repeats)
        print(f"tekrar {repeats}: {c.calls} çağrı, girdi ~{c.input_tokens:,} token, çıktı ~{c.output_tokens_low:,}–"
              f"{c.output_tokens_high:,} token (akıl yürütme dahil) -> tahmini ${c.usd_low:.2f}–${c.usd_high:.2f}")


def run(llm, evaluation, reference, loans: list[dict], repeats: int, local: Path = LOCAL,
        tables_dir: Path = TABLES, model: str = "") -> list[dict]:
    from api.domain.llm import LlmError
    from api.service.explain_service import ExplainService

    service = ExplainService(llm, evaluation, reference)
    local.mkdir(parents=True, exist_ok=True)
    raw, per_repeat = [], {m: [] for m in MODES}
    for repeat in range(repeats):
        for mode in MODES:
            rows = []
            for i, loan in enumerate(loans):
                record = {"mode": mode, "repeat": repeat, "loan": i}
                try:
                    r = service.explain(loan, constrained=mode == "constrained")
                except LlmError as e:
                    rows.append({"error": e.code})
                    raw.append({**record, "error": e.code})
                    continue
                m = note_metrics(r)
                rows.append(m)
                raw.append({**record, "text": r.text, "claims": _claims_text(r.claims),
                            "top": [f.code for f in r.package.top], "errors": list(r.verification.errors), **m})
            per_repeat[mode].append(summarize(rows))
            print(f"tekrar {repeat + 1}/{repeats} {mode}: bitti")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (local / f"raw_{stamp}.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in raw) + "\n",
                                              encoding="utf-8")
    (local / "loans.json").write_text(json.dumps(loans, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(local / "labeling.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=LABEL_COLUMNS)
        w.writeheader()
        w.writerows(labeling_rows(raw))
    table = aggregate(per_repeat)
    write_report(table, len(loans), repeats, model, tables_dir)
    return table


def score_command(local: Path = LOCAL, tables_dir: Path = TABLES) -> dict:
    with open(local / "labeling.csv", encoding="utf-8-sig") as f:
        result = score_labels(list(csv.DictReader(f)))
    pct = lambda v: "–" if np.isnan(v) else f"{100 * v:.1f}".replace(".", ",")      # noqa: E731
    (tables_dir / "explain_eval_matcher.md").write_text(
        "# Kısıtsız mod: etken eşleştiricisinin doğruluğu (elle etiketleme)\n\n"
        f"Etiketlenen not: {result['labeled']}. (kod, yön) çiftleri üzerinden.\n\n"
        "| ölçü | değer (%) |\n|---|---|\n"
        f"| birebir aynı küme | {pct(result['exact_match'])} |\n| kesinlik (precision) | {pct(result['precision'])} |\n"
        f"| duyarlılık (recall) | {pct(result['recall'])} |\n", encoding="utf-8")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true", help="havuz + seçim + maliyet tahmini (LLM çağrısı yok)")
    g.add_argument("--run", action="store_true", help="GERÇEK OpenAI çağrıları (maliyetli)")
    g.add_argument("--score-labels", action="store_true", help="etiketleme dosyasından eşleştirici doğruluğu")
    ap.add_argument("--repeats", type=int, default=1, help="kredi başına tekrar (varsayılan 1)")
    ap.add_argument("--pool", type=int, default=POOL_SIZE)
    a = ap.parse_args(argv)

    if a.score_labels:
        print(score_command())
        return
    settings, evaluation, reference = _services()
    loans, packages = prepare(evaluation, reference, a.pool)
    print_cost(packages, settings.llm_model)
    if a.dry_run:
        print("kuru çalıştırma: LLM çağrısı yapılmadı.")
        return
    if not settings.openai_api_key:
        sys.exit("OPENAI_API_KEY tanımlı değil")
    from api.integration.llm.client import OpenAiClient
    llm = OpenAiClient(settings.openai_api_key, settings.llm_model, settings.llm_timeout)
    c = estimate_cost([p.text for p in packages], a.repeats)
    print(f"ÇALIŞIYOR: {c.calls} çağrı, tahmini ${c.usd_low:.2f}–${c.usd_high:.2f}")
    run(llm, evaluation, reference, loans, a.repeats, model=settings.llm_model)
    print("yazıldı: reports/tables/explain_eval.csv, .md; ham çıktılar ve etiketleme dosyası:", LOCAL)


if __name__ == "__main__":
    main()
