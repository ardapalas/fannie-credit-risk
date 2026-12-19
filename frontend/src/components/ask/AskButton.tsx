// Her sayfada sag altta sabit "Soru sor" butonu. Panel acikken gizlenir.
import { useAsk } from "../../context/AskContext";
import "./ask.css";

export function AskButton() {
  const { open, loading, openPanel } = useAsk();
  return (
    <button
      type="button"
      className="ask-button"
      hidden={open}
      onClick={openPanel}
      aria-haspopup="dialog"
      aria-expanded={open}
    >
      {loading ? <span className="donen" aria-hidden="true" /> : <span className="ask-button-icon" aria-hidden="true">?</span>}
      Soru sor
      {loading && <span className="gorunmez">(cevap bekleniyor)</span>}
    </button>
  );
}
