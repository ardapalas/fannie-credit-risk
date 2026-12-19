// Ekranin ortasinda hata penceresi (alertdialog). Esc, "Tamam" veya arka plana tiklama kapatir.
import { useEffect, useRef, type ReactNode } from "react";
import "./ask/ask.css";

export function ErrorPopup({
  title,
  message,
  hint,
  onClose,
}: {
  title: string;
  message: string;
  hint?: ReactNode;
  onClose: () => void;
}) {
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    // data-ask-keep: bu pencereye tiklamak soru panelini kapatmasin
    <div
      className="error-popup-overlay"
      data-ask-keep
      onPointerDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="error-popup" role="alertdialog" aria-modal="true" aria-labelledby="error-popup-title" aria-describedby="error-popup-message">
        <h2 id="error-popup-title">{title}</h2>
        <p id="error-popup-message">{message}</p>
        {hint && <p className="kucuk ikincil">{hint}</p>}
        <button ref={closeRef} type="button" className="dugme dugme-birincil" onClick={onClose}>
          Tamam
        </button>
      </div>
    </div>
  );
}
