// Tek HTTP istemcisi: adres VITE_API_URL'den, zaman asimi, anlasilir Turkce hata mesajlari.

export const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/+$/, "");
const ZAMAN_ASIMI_MS = 15_000;

export class ApiHatasi extends Error {
  constructor(
    message: string,
    readonly tur: "baglanti" | "zaman_asimi" | "sunucu" | "istek",
    readonly durum?: number,
    readonly kod?: string, // API'nin detail.code alani (or. POST /ask: llm_not_configured)
  ) {
    super(message);
    this.name = "ApiHatasi";
  }
}

type Parametreler = Record<string, string | number | undefined | null>;

export async function apiGet<T>(yol: string, parametreler?: Parametreler, signal?: AbortSignal): Promise<T> {
  const url = new URL(API_URL + yol);
  for (const [anahtar, deger] of Object.entries(parametreler ?? {})) {
    if (deger !== undefined && deger !== null && deger !== "") url.searchParams.set(anahtar, String(deger));
  }
  return istek<T>(url, { headers: { Accept: "application/json" } }, signal);
}

export async function apiPost<T>(
  yol: string,
  govde: unknown,
  signal?: AbortSignal,
  zamanAsimiMs = ZAMAN_ASIMI_MS,
): Promise<T> {
  return istek<T>(
    new URL(API_URL + yol),
    { method: "POST", headers: { Accept: "application/json", "Content-Type": "application/json" }, body: JSON.stringify(govde) },
    signal,
    zamanAsimiMs,
  );
}

/** 422 ayrintisi: FastAPI dogrulama listesi ya da duz metin; {code, message} -> message */
function ayrintiMetni(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && "message" in detail) return String(detail.message);
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const alan = Array.isArray(d?.loc) ? d.loc.filter((x: unknown) => x !== "body").join(".") : "";
        return `${alan ? alan + ": " : ""}${d?.msg ?? ""}`;
      })
      .join(" · ");
  }
  return "";
}

async function istek<T>(url: URL, ayar: RequestInit, signal?: AbortSignal, zamanAsimiMs = ZAMAN_ASIMI_MS): Promise<T> {
  const zamanAsimi = AbortSignal.timeout(zamanAsimiMs);
  const birlesik = signal ? AbortSignal.any([signal, zamanAsimi]) : zamanAsimi;

  let yanit: Response;
  try {
    yanit = await fetch(url, { ...ayar, signal: birlesik });
  } catch (e) {
    if (signal?.aborted) throw e; // bilesen kapandi: sessizce iptal
    if (zamanAsimi.aborted) {
      throw new ApiHatasi(`API ${zamanAsimiMs / 1000} saniye içinde yanıt vermedi (${API_URL}).`, "zaman_asimi");
    }
    // Nasil baslatilacagi arayuzde (HataKutusu) gosterilir; burada sadece ne oldugu
    throw new ApiHatasi(`Sunucu yanıt vermiyor: ${API_URL}`, "baglanti");
  }

  if (!yanit.ok) {
    let ayrinti = "";
    let kod: string | undefined;
    try {
      const govde = await yanit.json();
      ayrinti = ayrintiMetni(govde?.detail);
      if (typeof govde?.detail?.code === "string") kod = govde.detail.code;
    } catch {
      /* govde JSON degil */
    }
    const tur = yanit.status >= 500 ? "sunucu" : "istek";
    throw new ApiHatasi(`API hatası (${yanit.status})${ayrinti ? `: ${ayrinti}` : ""}`, tur, yanit.status, kod);
  }
  return (await yanit.json()) as T;
}
