// Grafik renkleri (Recharts / SVG icin; CSS degiskenleri SVG ozniteliklerinde guvenilir degil).
// Batma ve erken kapanis HER grafikte ayni renk; ikisi tonla birlikte ACIKLIKLA da ayrilir
// (renk korlugunde ve gri baskida ayirt edilsin). Arayuz vurgusu #7B80C2 hicbir veride kullanilmaz.
// Gecerlilik: dataviz validate_palette.js, kart #f6f5f8 ve sayfa #ecebef zemini (2026-12-01):
//  - batma/erken: tum kontroller PASS (CVD dE 23,6; normal 32,5)
//  - erken, arayuz vurgusundan ayri (CVD 15,0; normal 18,1)
//  - kusak (3 renk, --pairs all): tum kontroller PASS (CVD 11,4; normal 18,2). En fazla 3 kusak.
//  - artiran/azaltan: PASS; azaltan cok daha acik (kontrast < 3:1, deger etiketle yazili). Dort renk birlikte
//    (batma, erken, artiran, azaltan; --pairs all) da PASS.
//  - harita rampasi (batma tonu) ve bolum rampasi (tas) --ordinal PASS.

export interface GrafikRenkleri {
  zemin: string;
  murekkep: string; // birincil metin
  ikincil: string;
  soluk: string; // eksen etiketleri
  izgara: string;
  eksen: string;
  batma: string;
  erken: string;
  /** Kusak karsilastirmasi (en fazla 3): sabit sira, dongu yok. Turuncu/kirmizi batma anlamina
   *  karismasin diye kullanilmadi. */
  kusak: [string, string, string];
  /** Egitim -> dogrulama -> test: ayni ton, artan koyuluk (sirali) */
  bolum: Record<"egitim" | "dogrulama" | "test", string>;
  /** Harita: tek tonlu sirali rampa, dusuk -> yuksek battı orani */
  harita: string[];
  /** Kredi degerlendirme etkenleri: riski artiran / azaltan */
  artiran: string;
  azaltan: string;
  haritaYok: string; // veri yok (eyalet listede degil)
  tarama: string; // yetersiz veri deseni
}

export const RENKLER: GrafikRenkleri = {
  zemin: "#f6f5f8",
  murekkep: "#17161f",
  ikincil: "#454354",
  soluk: "#585669",
  izgara: "#e1dfe8",
  eksen: "#b3b4c9",
  batma: "#c9571f", // turuncu
  erken: "#0f54a6", // koyu mavi
  kusak: ["#d0559a", "#9a7d00", "#0e6b45"],
  bolum: { egitim: "#a39b8f", dogrulama: "#746c61", test: "#443e37" },
  harita: ["#db9877", "#cb6f43", "#b04a17", "#82320c", "#561f05"],
  artiran: "#9c1f4f",
  azaltan: "#a3a51f",
  haritaYok: "#e1dfe8",
  tarama: "#85839a",
};
