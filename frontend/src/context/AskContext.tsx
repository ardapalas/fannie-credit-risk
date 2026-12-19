// Soru-cevap sohbet state'i. App seviyesinde tutulur: sayfa degisince gecmis SILINMEZ.
// Sadece tarayici belleginde; sayfa yenilenince sifirlanir (soru hicbir yerde saklanmaz).
import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { ApiHatasi } from "../api/client";
import { api } from "../api/endpoints";
import type { AskCategory, AskSource, ChatMessage } from "../api/types";

export interface UiMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  category?: AskCategory;
  sources?: AskSource[];
  link?: string | null;
  failed?: boolean; // API'ye ulasilamadi gibi LLM disi hata (sohbet icinde gosterilir)
}

interface AskState {
  open: boolean;
  loading: boolean;
  messages: UiMessage[];
  draft: string;
  error: ApiHatasi | null; // LLM hatasi -> ErrorPopup
  setDraft: (text: string) => void;
  openPanel: () => void;
  closePanel: () => void;
  send: (question: string) => Promise<void>;
  dismissError: () => void;
}

const HISTORY_LIMIT = 6; // backend ile ayni (api/domain/ask.py MAX_HISTORY_MESSAGES)
const AskContext = createContext<AskState | null>(null);

export function AskProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [messages, setMessages] = useState<UiMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<ApiHatasi | null>(null);
  const nextId = useRef(1);
  const loadingRef = useRef(false); // cift gonderimi state guncellemesini beklemeden engeller

  const send = useCallback(
    async (question: string) => {
      const text = question.trim();
      if (!text || loadingRef.current) return;
      loadingRef.current = true;
      setLoading(true);
      setDraft("");
      // Gecmis: basarili soru-cevaplar (hata mesajlari LLM'e gitmez)
      const history: ChatMessage[] = messages
        .filter((m) => !m.failed)
        .slice(-HISTORY_LIMIT)
        .map((m) => ({ role: m.role, content: m.content }));
      const userMessage: UiMessage = { id: nextId.current++, role: "user", content: text };
      setMessages((prev) => [...prev, userMessage]);

      try {
        const r = await api.ask({ question: text, history });
        setMessages((prev) => [
          ...prev,
          { id: nextId.current++, role: "assistant", content: r.answer, category: r.category, sources: r.sources, link: r.link },
        ]);
      } catch (e) {
        if (e instanceof ApiHatasi && e.kod?.startsWith("llm_")) {
          // LLM'e ulasilamadi: soru listeden cikar, metin kutusuna geri konur, ekranda popup
          setMessages((prev) => prev.filter((m) => m.id !== userMessage.id));
          setDraft(text);
          setError(e);
        } else {
          const message = e instanceof Error ? e.message : "Beklenmeyen hata.";
          setMessages((prev) => [
            ...prev,
            { id: nextId.current++, role: "assistant", content: `Cevap alınamadı. ${message}`, failed: true },
          ]);
        }
      } finally {
        loadingRef.current = false;
        setLoading(false);
      }
    },
    [messages],
  );

  const value = useMemo<AskState>(
    () => ({
      open,
      loading,
      messages,
      draft,
      error,
      setDraft,
      openPanel: () => setOpen(true),
      closePanel: () => setOpen(false),
      send,
      dismissError: () => setError(null),
    }),
    [open, loading, messages, draft, error, send],
  );

  return <AskContext.Provider value={value}>{children}</AskContext.Provider>;
}

export function useAsk(): AskState {
  const ctx = useContext(AskContext);
  if (!ctx) throw new Error("useAsk, AskProvider icinde kullanilmali");
  return ctx;
}
