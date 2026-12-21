// API endpoint'leri: tum fetch islemleri buradan gecer.
import { apiGet, apiPost } from "./client";
import type {
  AskRequest,
  AskResponse,
  DegerlendirmeSonucu,
  EyaletOzeti,
  ExplainResponse,
  KrediGirdisi,
  SecenekYaniti,
  KusakOzeti,
  ModelMetrigi,
  Olay,
  Saglik,
  SenaryoParametreleri,
  SenaryoSonucu,
  VintageSerisi,
} from "./types";

export const api = {
  saglik: (signal?: AbortSignal) => apiGet<Saglik>("/health", undefined, signal),

  kusaklar: (signal?: AbortSignal) => apiGet<KusakOzeti[]>("/cohorts", undefined, signal),

  /** ceyrek verilmezse butun kusaklar */
  vintagelar: (ceyrek?: string, olay?: Olay, signal?: AbortSignal) =>
    apiGet<VintageSerisi[]>("/vintages", { ceyrek, olay }, signal),

  /** yil verilmezse tum yillar (431 hucre) */
  eyaletler: (yil?: number, signal?: AbortSignal) => apiGet<EyaletOzeti[]>("/states", { yil }, signal),

  metrikler: (bolum?: "dogrulama" | "test", signal?: AbortSignal) =>
    apiGet<ModelMetrigi[]>("/model/metrics", { bolum }, signal),

  senaryo: (p: SenaryoParametreleri, signal?: AbortSignal) =>
    apiGet<SenaryoSonucu>("/scenarios", { issizlik: p.issizlik, ev_fiyati: p.ev_fiyati, faiz: p.faiz }, signal),

  krediSecenekleri: (signal?: AbortSignal) => apiGet<SecenekYaniti>("/loans/options", undefined, signal),

  krediDegerlendir: (girdi: KrediGirdisi, signal?: AbortSignal) =>
    apiPost<DegerlendirmeSonucu>("/loans/evaluate", girdi, signal),

  /** LLM birkac tur arac cagirabilir: zaman asimi 90 sn (digerleri 15 sn) */
  ask: (istek: AskRequest, signal?: AbortSignal) => apiPost<AskResponse>("/ask", istek, signal, 90_000),

  /** Risk notu (LLM + dogrulama): zaman asimi 90 sn */
  explainLoan: (loan: KrediGirdisi, signal?: AbortSignal) =>
    apiPost<ExplainResponse>("/loans/explain", loan, signal, 90_000),
};
