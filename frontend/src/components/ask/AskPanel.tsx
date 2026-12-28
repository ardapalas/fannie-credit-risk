// Soru-cevap paneli (~380px; dar ekranda tam ekran). Esc veya disari tiklama kapatir.
// State AskContext'te (App seviyesi): panel kapansa ya da sayfa degisse de sohbet durur.
import { useEffect, useRef, type FormEvent, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { Link } from "react-router-dom";
import type { AskSource } from "../../api/types";
import { useAsk, type UiMessage } from "../../context/AskContext";
import { ErrorPopup } from "../ErrorPopup";
import "./ask.css";

const MAX_CHARS = 500; // backend ile ayni (api/domain/ask.py MAX_QUESTION_CHARS)

const EXAMPLES = [
  "Florida'da 2007'de verilen kredilerin batma oranı ne?",
  "İşsizlik 4 puan artar, ev fiyatları %20 düşerse 36 ayda batma oranı ne olur?",
  "Test döneminde batma AUC'si en yüksek model hangisi?",
  "2006Q3 kuşağında 36. ayda birikimli batma oranı ne?",
];

const TOOL_LABELS: Record<string, string> = {
  cohort_summary: "Kuşak özeti",
  state_summary: "Eyalet × yıl",
  vintage_curve: "Vintage eğrisi",
  model_metrics: "Model metrikleri",
  stress_scenario: "Stres senaryosu",
  macro_series: "Makro seriler",
};

const SHOWN_ROWS = 12;
const numberFormat = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 4 });
const PLAIN_COLUMNS = new Set(["yil", "ay", "yas_ay"]); // binlik ayirac yok: 2007, "2.007" degil

function cell(column: string, v: string | number | boolean | null): string {
  if (v === null) return "—";
  if (typeof v === "boolean") return v ? "evet" : "hayır";
  if (typeof v === "number") return PLAIN_COLUMNS.has(column) ? String(v) : numberFormat.format(v);
  return v;
}

function SourceTable({ source }: { source: AskSource }) {
  const args = Object.entries(source.args)
    .filter(([, v]) => v !== null && v !== undefined)
    .map(([k, v]) => `${k}=${v}`)
    .join(", ");
  const columns = source.rows.length ? Object.keys(source.rows[0]) : [];
  return (
    <div className="ask-source">
      <p className="ask-source-title">
        {TOOL_LABELS[source.tool] ?? source.tool}
        {args && <span> · {args}</span>}
      </p>
      {columns.length > 0 && (
        <div className="tablo-kap">
          <table>
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c}>{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {source.rows.slice(0, SHOWN_ROWS).map((row, i) => (
                <tr key={i}>
                  {columns.map((c) => (
                    <td key={c} className="sayi">
                      {cell(c, row[c])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {source.rows.length > SHOWN_ROWS && <p className="kucuk ikincil">… {source.rows.length - SHOWN_ROWS} satır daha</p>}
    </div>
  );
}

/** LLM cevabindaki **kalin** isaretleri. Metin React dugumu olarak yazilir (HTML yorumlanmaz); eslesmeyen ** aynen kalir. */
function withBold(text: string) {
  return text.split(/\*\*(?=\S)([^\n]*?\S)\*\*/g).map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part));
}

function Message({ message, onNavigate }: { message: UiMessage; onNavigate: () => void }) {
  if (message.role === "user") return <div className="ask-msg ask-user">{message.content}</div>;
  return (
    <div className={message.failed ? "ask-msg ask-assistant ask-failed" : "ask-msg ask-assistant"}>
      {withBold(message.content)}
      {message.link && (
        <Link to={message.link} className="ask-link" onClick={onNavigate}>
          Kredi Değerlendirme sayfasına git →
        </Link>
      )}
      {message.sources && message.sources.length > 0 && (
        <details className="ask-sources">
          <summary>Kullanılan veri ({message.sources.length})</summary>
          {message.sources.map((s, i) => (
            <SourceTable key={i} source={s} />
          ))}
        </details>
      )}
    </div>
  );
}

function focusAskButton() {
  // Buton panel kapaninca yeniden gorunur; bir sonraki karede odak ona doner (klavye kullanicisi icin)
  requestAnimationFrame(() => document.querySelector<HTMLButtonElement>(".ask-button")?.focus());
}

export function AskPanel() {
  const { open, loading, messages, draft, error, setDraft, send, closePanel } = useAsk();
  const panelRef = useRef<HTMLElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  // Esc ve disari tiklama kapatir. Hata penceresi aciksa once o kapanir (kendi Esc'i var).
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !error) {
        closePanel();
        focusAskButton();
      }
    };
    const onPointerDown = (e: PointerEvent) => {
      const target = e.target as Element;
      if (error || panelRef.current?.contains(target) || target.closest?.("[data-ask-keep]")) return;
      closePanel();
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [open, error, closePanel]);

  // Acilinca ve cevap gelince odak metin kutusunda
  useEffect(() => {
    if (open && !loading) inputRef.current?.focus();
  }, [open, loading]);

  // Yeni mesajda en alta kaydir
  useEffect(() => {
    const list = listRef.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, [messages, loading, open]);

  if (!open) return null;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void send(draft);
  };
  const onKeyDown = (e: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    // Enter gonderir, Shift+Enter yeni satir
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send(draft);
    }
  };

  return (
    <aside ref={panelRef} className="ask-panel" role="dialog" aria-modal="false" aria-labelledby="ask-title">
      <header className="ask-head">
        <h2 id="ask-title">Soru sor</h2>
        <button
          type="button"
          className="ask-close"
          aria-label="Paneli kapat"
          onClick={() => {
            closePanel();
            focusAskButton();
          }}
        >
          ×
        </button>
      </header>

      <div ref={listRef} className="ask-list" aria-live="polite">
        {messages.length === 0 && (
          <div className="ask-empty">
            <p>
              Kuşaklar, eyaletler, model sonuçları, stres senaryoları ve makro seriler hakkında sorabilirsiniz.
              Cevaplar yalnızca toplulaştırılmış veriden gelir.
            </p>
            <div className="ask-examples">
              {EXAMPLES.map((q) => (
                <button key={q} type="button" className="dugme" disabled={loading} onClick={() => void send(q)}>
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m) => (
          <Message key={m.id} message={m} onNavigate={closePanel} />
        ))}
        {loading && (
          <div className="ask-msg ask-assistant ask-loading" role="status">
            <span className="donen" aria-hidden="true" />
            Cevap hazırlanıyor…
          </div>
        )}
      </div>

      <form className="ask-form" onSubmit={submit}>
        <textarea
          ref={inputRef}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
          maxLength={MAX_CHARS}
          rows={2}
          disabled={loading}
          placeholder="Sorunuzu yazın…"
          aria-label="Soru"
        />
        <div className="ask-form-row">
          <span className="kucuk ikincil sayi">
            {draft.length}/{MAX_CHARS}
          </span>
          <button type="submit" className="dugme dugme-birincil" disabled={loading || !draft.trim()}>
            {loading ? "Bekleniyor…" : "Gönder"}
          </button>
        </div>
        <p className="ask-note">Araştırma prototipi; kredi kararı için kullanılamaz.</p>
      </form>
    </aside>
  );
}

const ERROR_TITLES: Record<string, string> = {
  llm_not_configured: "OpenAI anahtarı tanımlı değil",
  llm_auth_failed: "OpenAI anahtarı geçersiz",
  llm_unreachable: "OpenAI'ye ulaşılamıyor",
  llm_rate_limited: "Çok fazla istek",
};

/** LLM hatasinda ekranda popup. Panel kapali olsa da gosterilir (cevap beklerken panel kapatilabilir). */
export function AskErrorPopup() {
  const { error, dismissError } = useAsk();
  if (!error) return null;
  const keyProblem = error.kod === "llm_not_configured" || error.kod === "llm_auth_failed";
  // API mesaji "API hatası (503): ..." biciminde; popup'ta sadece aciklama kismi
  const message = error.message.replace(/^API hatası \(\d+\): /, "");
  return (
    <ErrorPopup
      title={ERROR_TITLES[error.kod ?? ""] ?? "Soru-cevap servisi kullanılamıyor"}
      message={message}
      hint={
        keyProblem ? (
          <>
            <code>.env</code> dosyasına geçerli bir <code>OPENAI_API_KEY</code> ekleyip API'yi yeniden başlatın.
          </>
        ) : undefined
      }
      onClose={dismissError}
    />
  );
}
