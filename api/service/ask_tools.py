"""POST /ask araçları: araç adı -> mevcut servis çağrısı. Kod kopyası yok; servisler.py'yi sarar.

Her araç {"rows": [...], ...} döndürür. Geçersiz argümanda exception fırlatmaz, {"error": "..."} döndürür:
model argümanı düzeltebilir ya da NO_DATA yazar. Satırlar toplulaştırılmış; tekil kredi yok.
"""
import inspect
import re
from datetime import date

from api.domain import ask, izgara
from api.domain.nesneler import SenaryoParametreleri
from api.integration.db.repository import MakroDeposu
from api.service.servisler import (EyaletServisi, KusakServisi, MetrikServisi, SenaryoBulunamadi,
                                   SenaryoServisi, VintageServisi)

_QUARTER_RE = re.compile(r"^\d{4}Q[1-4]$")
_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
_STEP = 12                      # eğrilerde 12 ayda bir nokta (+ son nokta): LLM'e giden veri küçük kalır


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 4)


def _every_step(points: list, age) -> list:
    """Yaşı 12'nin katı olan noktalar + son nokta."""
    if not points:
        return []
    chosen = [p for p in points if age(p) % _STEP == 0]
    return chosen if chosen and chosen[-1] is points[-1] else chosen + [points[-1]]


def _quarter_error(quarter) -> str | None:
    if not isinstance(quarter, str) or not _QUARTER_RE.match(quarter):
        return f"çeyrek YYYYQn biçiminde olmalı: {quarter!r}"
    if not ask.FIRST_QUARTER <= quarter <= ask.LAST_QUARTER:
        return f"veri {ask.FIRST_QUARTER}-{ask.LAST_QUARTER} arasında; {quarter} yok"
    return None


def _month(text) -> date | None:
    m = _MONTH_RE.match(text) if isinstance(text, str) else None
    if not m or not 1 <= int(m.group(2)) <= 12:
        return None
    return date(int(m.group(1)), int(m.group(2)), 1)


class AskTools:
    def __init__(self, cohorts: KusakServisi, states: EyaletServisi, vintages: VintageServisi,
                 metrics: MetrikServisi, scenarios: SenaryoServisi, macro: MakroDeposu):
        self.cohorts, self.states, self.vintages = cohorts, states, vintages
        self.metrics, self.scenarios, self.macro = metrics, scenarios, macro

    def run(self, name: str, args: dict | None) -> dict:
        tool = getattr(self, f"_tool_{name}", None)
        if tool is None:
            return {"error": f"bilinmeyen araç: {name}"}
        if not isinstance(args, dict):
            return {"error": "argümanlar geçerli JSON değil"}
        expected = set(inspect.signature(tool).parameters)
        if set(args) != expected:       # strict şemada olmamalı; yine de aracı çağırmadan reddet
            return {"error": f"argümanlar {sorted(expected)} olmalı"}
        return tool(**args)

    def _tool_cohort_summary(self, quarter: str | None) -> dict:
        if quarter is not None and (err := _quarter_error(quarter)):
            return {"error": err}
        rows = [{"ceyrek": k.ceyrek, "kredi_sayisi": k.kredi_sayisi, "batti_orani": _r(k.batti_orani),
                 "erken_orani": _r(k.erken_orani), "acik_orani": _r(k.sansurlu_orani)}
                for k in self.cohorts.hepsi() if quarter is None or k.ceyrek == quarter]
        return {"rows": rows, "not": "oranlar gözlem sonuna (Şubat 2020) kadar; %5 örneklem"}

    def _tool_state_summary(self, state: str | None, year: int | None) -> dict:
        if state is None and year is None:
            return {"error": "eyalet veya yıldan en az biri verilmeli"}
        if state is not None:
            state = state.upper()
            if state not in ask.STATES:
                return {"error": f"bilinmeyen eyalet kodu: {state}"}
        if year is not None and not ask.FIRST_YEAR <= year <= ask.LAST_YEAR:
            return {"error": f"veri {ask.FIRST_YEAR}-{ask.LAST_YEAR} yıllarında; {year} yok"}
        rows = [{"eyalet": e.eyalet, "yil": e.yil, "kredi_sayisi": e.kredi_sayisi,
                 "batti_orani": _r(e.batti_orani), "gizli": e.gizli}
                for e in self.states.listele(year) if state is None or e.eyalet == state]
        return {"rows": rows, "not": "gizli=true: 30'dan az kredi, değer gösterilmez (küçük hücre kuralı)"}

    def _tool_vintage_curve(self, quarter: str, event: str, series: str | None) -> dict:
        if err := _quarter_error(quarter):
            return {"error": err}
        if event not in ("batti", "erken_kapatti"):
            return {"error": f"olay batti veya erken_kapatti olmalı: {event}"}
        rows = []
        for s in self.vintages.seriler(quarter, event):
            if series is not None and s.seri != series:
                continue
            rows += [{"seri": s.seri, "yas_ay": p.yas, "birikimli_oran": _r(p.deger)}
                     for p in _every_step(s.noktalar, lambda p: p.yas)]
        return {"rows": rows, "not": "lgbm serisi sadece 2009-2012 kuşaklarında"}

    def _tool_model_metrics(self, split: str | None) -> dict:
        if split not in (None, "dogrulama", "test"):
            return {"error": f"bölüm dogrulama veya test olmalı: {split}"}
        rows = [{"metrik": m.metrik, "model": m.model, "kalibrasyon": m.durum, "bolum": m.bolum,
                 "deger": _r(m.deger)} for m in self.metrics.listele(split)]
        return {"rows": rows, "not": "t/g: tahmin/gerçek oranı; batma_yakala_x: en riskli %x dilimdeki batma payı"}

    def _tool_stress_scenario(self, unemployment: float, house_price: float, rate: float) -> dict:
        try:
            result = self.scenarios.en_yakin_senaryo(SenaryoParametreleri(unemployment, house_price, rate))
        except ValueError:
            return {"error": f"aralık dışı; işsizlik {izgara.ISSIZLIK[0]:g}..{izgara.ISSIZLIK[-1]:g}, ev fiyatı "
                             f"{izgara.EV_FIYATI[0]:g}..{izgara.EV_FIYATI[-1]:g}, faiz "
                             f"{izgara.FAIZ[0]:g}..{izgara.FAIZ[-1]:g}"}
        except SenaryoBulunamadi:
            return {"error": "bu senaryo noktası hesaplanmamış"}
        u = result.kullanilan
        rows = [{"ay": a.ay, "birikimli_batma": _r(a.batma), "birikimli_erken": _r(a.erken)}
                for a in _every_step(result.egri, lambda a: a.ay)]
        return {"rows": rows, "portfoy": izgara.PORTFOY_ACIKLAMA,
                "kullanilan": {"issizlik": u.issizlik, "ev_fiyati": u.ev_fiyati, "faiz": u.faiz},
                "not": f"şoklar {result.gecis} ayda doğrusal; ay 1 = Ocak 2010"}

    def _tool_macro_series(self, state: str, start: str, end: str) -> dict:
        state = state.upper() if isinstance(state, str) else state
        if state not in ask.STATES:
            return {"error": f"bilinmeyen eyalet kodu: {state}"}
        first, last = _month(start), _month(end)
        if first is None or last is None:
            return {"error": "tarihler YYYY-MM biçiminde olmalı"}
        if first > last:
            return {"error": "başlangıç bitişten sonra"}
        if (last.year - first.year) * 12 + last.month - first.month + 1 > ask.MAX_MACRO_MONTHS:
            return {"error": f"en fazla {ask.MAX_MACRO_MONTHS} ay istenebilir; aralığı daraltın"}
        rows = [{k: (_r(v) if isinstance(v, float) else v) for k, v in r.items()}
                for r in self.macro.donem(state, first, last)]
        if not rows:
            return {"error": f"veri {ask.FIRST_MACRO_MONTH}-{ask.LAST_MACRO_MONTH} arasında; bu aralıkta kayıt yok"}
        return {"rows": rows, "not": "hpi_eyalet: eyalet ev fiyat endeksi (FRED); faiz_30y ve issizlik_abd ulusal"}
