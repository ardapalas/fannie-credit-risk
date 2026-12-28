import type { KrediGirdisi, SecenekYaniti } from "../api/types";

/** Ornek krediler. HEPSI SENTETIK: hicbir gercek Fannie Mae kredisi kullanilmaz.
 *  Kurallar src/eval/explain_eval.py'deki build_pool ile ayni (sok yok, ay 2005-2012); uyumu
 *  api/tests/test_sample_loans.py denetler. React'e bagli degil: test bu dosyayi Node ile dogrudan calistirir. */

type Options = Pick<SecenekYaniti, "kodlar" | "eyaletler" | "egitim_araliklari" | "kombinasyonlar">;

const COMMON = {
  ilk_ev: "N", vade: 360, kanal: "R", konut_tipi: "SF", oturma_durumu: "P",
  issizlik_artis: 0, ev_fiyati_degisim: 0, faiz_degisim: 0,
} as const;

/** Yorumlardaki oranlar: model-v1, 36 ay birikimli batma (2005-2012 ortalamasi %2,54). */
export const PROFILES: { id: "low" | "medium" | "high"; label: string; loan: KrediGirdisi }[] = [
  {
    id: "low", label: "Düşük risk",              // %0,06
    loan: { ...COMMON, kredi_skoru: 790, ortak_borclu_skoru: 785, borclu_sayisi: 2, borc_gelir: 25, faiz: 4.875,
            tutar: 220000, ltv: 60, cltv: 60, kredi_amaci: "R", mi_yuzdesi: 0, mi_tipi: "yok", eyalet: "TX",
            degerlendirme_ay: "2010-06" },
  },
  {
    id: "medium", label: "Orta risk",            // %2,72
    loan: { ...COMMON, kredi_skoru: 660, ortak_borclu_skoru: null, borclu_sayisi: 1, borc_gelir: 40, faiz: 5.375,
            tutar: 160000, ltv: 80, cltv: 80, kredi_amaci: "P", mi_yuzdesi: 0, mi_tipi: "yok", eyalet: "OH",
            degerlendirme_ay: "2009-06" },
  },
  {
    id: "high", label: "Yüksek risk",            // %20,11
    loan: { ...COMMON, kredi_skoru: 640, ortak_borclu_skoru: null, borclu_sayisi: 1, borc_gelir: 45, faiz: 6.875,
            tutar: 220000, ltv: 95, cltv: 95, kredi_amaci: "P", mi_yuzdesi: 30, mi_tipi: "1", eyalet: "FL",
            degerlendirme_ay: "2007-06" },
  },
];

const FIRST_YEAR = 2005;
const YEARS = 8;                                  // 2005-01 - 2012-12: modelin gordugu donem
const TERMS = [180, 240, 360];
const EXCLUDED_STATES = ["GU", "VI"];             // kucuk bolgeler

/** Egitim araligindan (p01-p99) ve gorulen kombinasyonlardan tek sentetik kredi. random: [0, 1) */
export function randomLoan(options: Options, random: () => number = Math.random): KrediGirdisi {
  const pick = <T,>(list: readonly T[]): T => list[Math.floor(random() * list.length)];
  const uniform = (field: string, step = 1) => {
    const { p01, p99 } = options.egitim_araliklari[field];
    const v = Math.round((p01 + random() * (p99 - p01)) / step) * step;
    return Math.min(p99, Math.max(p01, v));       // yuvarlama araligin disina tasirmasin
  };
  const code = <K extends "ilk_ev" | "kanal">(field: K) => pick(options.kodlar[field]).kod as KrediGirdisi[K];

  const borrowers = random() < 0.45 ? 2 : 1;
  const score = uniform("kredi_skoru");
  const ltv = uniform("ltv");
  const insured = ltv > 80;
  const month = Math.floor(random() * YEARS * 12);
  return {
    kredi_skoru: score,
    ortak_borclu_skoru: borrowers === 2 ? Math.min(850, Math.max(300, score - 40 + Math.floor(random() * 81))) : null,
    borclu_sayisi: borrowers,
    borc_gelir: uniform("borc_gelir"),
    ilk_ev: code("ilk_ev"),
    faiz: uniform("faiz", 0.125),
    tutar: uniform("tutar", 1000),
    vade: pick(TERMS),
    ltv,
    cltv: Math.max(ltv, uniform("cltv")),
    ...pick(options.kombinasyonlar),
    kanal: code("kanal"),
    mi_yuzdesi: insured ? uniform("mi_yuzdesi") : 0,
    mi_tipi: insured ? pick(["1", "2"] as const) : "yok",
    eyalet: pick(options.eyaletler.filter((e) => !EXCLUDED_STATES.includes(e))),
    degerlendirme_ay: `${FIRST_YEAR + Math.floor(month / 12)}-${String((month % 12) + 1).padStart(2, "0")}`,
    issizlik_artis: 0,
    ev_fiyati_degisim: 0,
    faiz_degisim: 0,
  };
}
