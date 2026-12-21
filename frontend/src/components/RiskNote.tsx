// Kredi degerlendirme: "Risk notu" karti (POST /loans/explain). Not, EKRANDAKI sonucun girdisiyle istenir;
// form o girdiden farklilasirsa "guncel degil" isaretlenir. LLM yoksa (llm_hazir false ya da 503) kart gizlenir.
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiHatasi } from "../api/client";
import { api } from "../api/endpoints";
import type { ExplainResponse, KrediGirdisi } from "../api/types";
import { useApi } from "../hooks/useApi";
import { ErrorPopup } from "./ErrorPopup";
import "./risk-note.css";

const ERROR_TITLES: Record<string, string> = {
  llm_rate_limited: "Çok fazla istek",
  llm_no_answer: "Risk notu yazılamadı",
};

export function RiskNote({
  loan,
  stale,
  busy,
}: {
  loan: KrediGirdisi; // ekrandaki degerlendirme sonucunun girdisi
  stale: boolean; // form bu girdiden farkli mi
  busy: boolean; // yeni degerlendirme suruyor: buton kilitli
}) {
  const health = useApi((s) => api.saglik(s), "saglik");
  const [note, setNote] = useState<ExplainResponse>();
  const [loading, setLoading] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [error, setError] = useState<ApiHatasi | Error>();
  const abort = useRef<AbortController>();

  useEffect(() => () => abort.current?.abort(), []);

  const create = async () => {
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    setLoading(true);
    try {
      setNote(await api.explainLoan(loan, controller.signal));
    } catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof ApiHatasi && e.durum === 503) setUnavailable(true); // LLM/referans yok: kart gizlenir
      else setError(e instanceof Error ? e : new Error(String(e)));
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  };

  const dismiss = useCallback(() => setError(undefined), []);

  if (unavailable || !health.veri?.llm_hazir) return null;

  const v = note?.dogrulama;
  const verified = v ? v.sayilar_gecti && v.etkenler_gecti && v.kiyas_gecti : false;
  const code = error instanceof ApiHatasi ? error.kod ?? "" : "";

  return (
    <div className="kart risk-note" aria-busy={loading}>
      <div className="risk-note-head">
        <h2>Risk notu</h2>
        <button type="button" className="dugme dugme-birincil" onClick={create} disabled={loading || busy}>
          {loading ? "Yazılıyor…" : note ? "Notu yeniden oluştur" : "Risk notu oluştur"}
        </button>
      </div>
      <p className="kucuk ikincil">
        Yapay zekâ (LLM) ekrandaki sonuçtan kısa bir not yazar. Sayılar Python'da hesaplanır; metindeki sayılar ve
        etkenler otomatik doğrulanır. Etkenler model açısından katkıdır, neden değildir.
      </p>

      {loading && (
        <div className="durum" role="status" aria-live="polite">
          <span className="donen" aria-hidden="true" />
          Not yazılıyor…
        </div>
      )}

      {note && !loading && (
        <div aria-live="polite">
          {stale && (
            <p className="risk-note-stale" role="note">
              Güncel değil: form, notun yazıldığı değerlendirmeden farklı. Yeniden değerlendirip notu yeniden oluşturun.
            </p>
          )}
          <p className={stale ? "risk-note-text risk-note-text-stale" : "risk-note-text"}>{note.metin}</p>
          {verified ? (
            <p className="risk-note-badge">Sayılar ve etkenler doğrulandı ✓</p>
          ) : (
            <details className="risk-note-badge risk-note-badge-fail">
              <summary>Doğrulama başarısız</summary>
              <ul>
                {v!.hatalar.map((h) => (
                  <li key={h}>{h}</li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}

      {error && (
        <ErrorPopup
          title={ERROR_TITLES[code] ?? "Risk notu oluşturulamadı"}
          message={error.message.replace(/^API hatası \(\d+\): /, "")}
          onClose={dismiss}
        />
      )}
    </div>
  );
}
