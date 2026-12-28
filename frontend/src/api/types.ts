// API yanit tipleri: api/schemas/yanitlar.py ile birebir ayni (alan adlari API'deki gibi).
// Hepsi toplulastirilmis veri; kredi bazinda bilgi yok.

export type Olay = "batti" | "erken_kapatti";
export type Bolum = "egitim" | "dogrulama" | "test";
export type Seri = "gercek" | "lgbm";

export interface Saglik {
  durum: string;
  veritabani: boolean;
  llm_hazir: boolean; // OPENAI_API_KEY tanimli mi (POST /ask, POST /loans/explain)
  senaryo_sayisi: number;
  senaryo_izgara_boyutu: number;
}

export interface EgriNoktasi {
  yas: number; // ay
  deger: number; // birikimli oran, 0-1
}

export interface VintageSerisi {
  ceyrek: string;
  bolum: Bolum;
  olay: Olay;
  seri: Seri;
  noktalar: EgriNoktasi[];
}

export interface KusakOzeti {
  ceyrek: string;
  bolum: Bolum;
  kredi_sayisi: number;
  batti_orani: number;
  erken_orani: number;
  sansurlu_orani: number;
}

export interface EyaletOzeti {
  eyalet: string; // posta kodu (CA, TX ...)
  yil: number;
  kredi_sayisi: number | null; // null: 30'dan az kredi (gizli)
  batti_orani: number | null;
  gizli: boolean;
}

export type MetrikAdi =
  | "log_loss"
  | "batma_auc"
  | "batma_gini"
  | "batma_t/g"
  | "erken_auc"
  | "erken_gini"
  | "erken_t/g"
  | "batma_yakala_5"
  | "batma_yakala_10"
  | "batma_yakala_20";

export interface ModelMetrigi {
  metrik: MetrikAdi;
  model: string; // "LightGBM" | "Sinir agi" | "Lojistik reg."
  durum: "once" | "sonra"; // kalibrasyon oncesi / sonrasi
  bolum: "dogrulama" | "test";
  deger: number;
}

export interface SenaryoParametreleri {
  issizlik: number; // puan
  ev_fiyati: number; // yuzde (-10 = %10 dusus)
  faiz: number; // puan
}

export interface SenaryoAyi {
  ay: number;
  batma: number;
  erken: number;
  acik: number;
}

export interface SenaryoSonucu {
  istenen: SenaryoParametreleri;
  kullanilan: SenaryoParametreleri;
  gecis: number;
  ufuk: number;
  portfoy: string;
  egri: SenaryoAyi[];
}

// ------------------------------------------------------------------ kredi degerlendirme
// api/schemas/kredi.py ile birebir ayni.
export interface KrediGirdisi {
  kredi_skoru: number;
  ortak_borclu_skoru: number | null;
  borclu_sayisi: number;
  borc_gelir: number | null;
  ilk_ev: "Y" | "N" | "U";
  faiz: number;
  tutar: number;
  vade: number;
  ltv: number;
  cltv: number | null;
  kredi_amaci: "P" | "C" | "R" | "U";
  kanal: "R" | "C" | "B";
  mi_yuzdesi: number | null;
  mi_tipi: "1" | "2" | "yok";
  eyalet: string;
  konut_tipi: "SF" | "PU" | "CO" | "MH" | "CP";
  oturma_durumu: "P" | "S" | "I";
  degerlendirme_ay: string; // YYYY-AA
  issizlik_artis: number;
  ev_fiyati_degisim: number; // yuzde
  faiz_degisim: number;
}

export interface OzetNokta {
  ay: number;
  batma: number;
  erken: number;
}

export interface DegerlendirmeEgriNoktasi extends OzetNokta {
  acik: number;
  aylik_batma: number;
  aylik_erken: number;
}

export interface Etken {
  ozellik: string;
  ad: string;
  deger: string;
  katki: number; // batma ham skoruna katki (pozitif: riski artirir)
}

export interface DegerlendirmeSonucu {
  ozet: OzetNokta[];
  egri: DegerlendirmeEgriNoktasi[];
  aciklama: { ay: number; birim: string; taban: number; etkenler: Etken[] };
  uyarilar: string[];
  varsayimlar: Record<string, string | number>;
  not: string;
}

export interface Secenek {
  kod: string;
  ad: string;
}

export interface SecenekYaniti {
  kodlar: Record<"kanal" | "kredi_amaci" | "oturma_durumu" | "konut_tipi" | "ilk_ev" | "mi_tipi", Secenek[]>;
  eyaletler: string[];
  araliklar: Record<string, { en_az: number; en_cok: number }>;
  egitim_araliklari: Record<string, { p01: number; p99: number }>;
  // Egitimde >= 30 kredide gorulen kombinasyonlar (yalniz kodlar)
  kombinasyonlar: Pick<KrediGirdisi, "konut_tipi" | "oturma_durumu" | "kredi_amaci">[];
  makro_aylar: { ilk: string; son: string; varsayilan: string };
  ornek_kredi: KrediGirdisi;
  not: string;
}

// POST /ask: api/schemas/ask.py ile birebir ayni.
export type AskCategory = "data" | "loan" | "off_topic" | "no_data";

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface AskRequest {
  question: string; // 1-500 karakter
  history: ChatMessage[]; // en fazla son 6 mesaj
}

export interface AskSource {
  tool: string;
  args: Record<string, unknown>;
  rows: Record<string, string | number | boolean | null>[];
}

export interface AskResponse {
  category: AskCategory;
  answer: string;
  sources: AskSource[];
  link: string | null;
}

// POST /loans/explain (risk notu): api/schemas/explain.py ile birebir ayni. Istek govdesi: KrediGirdisi.
export interface NoteFactor {
  ozellik_kodu: string;
  yon: "artiriyor" | "azaltiyor";
}

export interface ExplainVerification {
  sayilar_gecti: boolean; // metindeki her sayi verilen sayilardan biri
  etkenler_gecti: boolean; // etkenler ilk 5 icinde, yon SHAP isaretiyle ayni
  kapsama: number; // ilk 3 etkenden kaci anildi (0-3)
  kiyas_gecti: boolean; // Python'un urettigi kiyas cumlesi metinde birebir
  hatalar: string[];
}

export interface ExplainResponse {
  metin: string;
  etkenler: NoteFactor[];
  dogrulama: ExplainVerification;
}
