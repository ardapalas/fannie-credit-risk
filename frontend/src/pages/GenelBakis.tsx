import { useMemo, useRef } from "react";
import { api } from "../api/endpoints";
import type { Bolum, KusakOzeti, MetrikAdi } from "../api/types";
import { VeriDurumu } from "../components/Durum";
import { AkisBolumu } from "../components/genel/AkisBolumu";
import {
  KalibrasyonGorseli,
  KrediAyGorseli,
  ModelGorseli,
  StresGorseli,
  VeriGorseli,
} from "../components/genel/AkisGorselleri";
import { HeroKart, type HeroMetrik } from "../components/genel/HeroKart";
import { KusakEgrileri } from "../components/genel/KusakEgrileri";
import { MetrikTablosu } from "../components/MetrikTablosu";
import { ondalik, sayi, yuzde } from "../bicim";
import { useApi } from "../hooks/useApi";
import { useBelirme } from "../hooks/useBelirme";
import { useYumusakKaydirma } from "../hooks/useYumusakKaydirma";

// Akis gorselleri: kredi-ay karti icin en cok batan kusak; stres karti icin senaryo izgarasindan dort nokta
const ORNEK_KUSAK = "2007Q4";
const STRES_NOKTALARI = [
  { issizlik: 0, ev_fiyati: 0, faiz: 0 },
  { issizlik: 2, ev_fiyati: -10, faiz: 0 },
  { issizlik: 4, ev_fiyati: -20, faiz: 0 },
  { issizlik: 6, ev_fiyati: -30, faiz: 0 },
];

export function GenelBakis() {
  const kusaklar = useApi((s) => api.kusaklar(s), "kusaklar");
  const metrikler = useApi((s) => api.metrikler(undefined, s), "metrikler");
  const egriler = useApi((s) => api.vintagelar(undefined, "batti", s), "egriler");
  const ornek = useApi((s) => api.vintagelar(ORNEK_KUSAK, undefined, s), "ornek");
  const senaryolar = useApi((s) => Promise.all(STRES_NOKTALARI.map((p) => api.senaryo(p, s))), "senaryolar");
  const kok = useRef<HTMLDivElement>(null);

  useYumusakKaydirma();
  useBelirme(kok, [kusaklar, metrikler, egriler].flatMap((d) => [d.veri, d.hata]).map(Boolean).join());

  const hero = useMemo<HeroMetrik[] | undefined>(() => {
    const k = kusaklar.veri;
    if (!k) return undefined;
    const metrik = (ad: MetrikAdi, bolum: "dogrulama" | "test" = "test") =>
      metrikler.veri?.find((m) => m.metrik === ad && m.model === "LightGBM" && m.bolum === bolum && m.durum === "sonra")
        ?.deger;
    const bicimle = (v: number | undefined, f: (v: number) => string) => (v === undefined ? "—" : f(v));
    const auc = (v: number | undefined) => bicimle(v, (x) => ondalik(x, 3));
    const pay = (v: number | undefined) => bicimle(v, (x) => yuzde(x, 0));
    const kredi = (liste: KusakOzeti[]) => sayi(liste.reduce((t, x) => t + x.kredi_sayisi, 0));
    const bolum = (b: Bolum) => k.filter((x) => x.bolum === b);
    const bolumler = (f: (liste: KusakOzeti[]) => string) => [
      { ad: "Eğitim", deger: f(bolum("egitim")) },
      { ad: "Doğrulama", deger: f(bolum("dogrulama")) },
      { ad: "Test", deger: f(bolum("test")) },
    ];
    return [
      { etiket: "Kredi", deger: kredi(k), not: "Her çeyrekten kredilerin %5'i", ekler: bolumler(kredi) },
      {
        etiket: "Kuşak",
        deger: sayi(k.length),
        not: "2005Q1 – 2012Q4 (çeyrek)",
        ekler: bolumler((l) => sayi(l.length)),
      },
      {
        etiket: "Test batma AUC",
        deger: auc(metrik("batma_auc")),
        not: "LightGBM, 2010–2012 kredileri",
        ekler: [
          { ad: "Test Gini", deger: auc(metrik("batma_gini")) },
          { ad: "Doğrulama AUC", deger: auc(metrik("batma_auc", "dogrulama")) },
        ],
      },
      {
        etiket: "En riskli %10'un yakaladığı batma",
        deger: pay(metrik("batma_yakala_10")),
        not: "Test; rastgele seçimde %10 olurdu",
        ekler: [
          { ad: "En riskli %5", deger: pay(metrik("batma_yakala_5")) },
          { ad: "En riskli %20", deger: pay(metrik("batma_yakala_20")) },
        ],
      },
    ];
  }, [kusaklar.veri, metrikler.veri]);

  return (
    <div ref={kok}>
      <section className="hero">
        <div className="hero-metin">
          <h1>Kredi batar&nbsp;mı, batarsa ne&nbsp;zaman?</h1>
          <p>
            Bir konut kredisinin batıp batmayacağını ve ne zaman batacağını aylık bazda tahmin eden, erken
            kapanışı ayrı bir yarışan risk olarak ele alan ayrık zamanlı hazard modeli.
          </p>
        </div>
        <div className="hero-yuva">
          <VeriDurumu durum={kusaklar}>{() => hero && <HeroKart metrikler={hero} />}</VeriDurumu>
        </div>
        <div className="hero-grafik">
          {!kusaklar.hata && <VeriDurumu durum={egriler}>{(e) => <KusakEgrileri seriler={e} />}</VeriDurumu>}
        </div>
        <p className="hero-grafik-not">
          <span>Her çizgi bir kuşak: 2005–2012 kredilerinin birikimli batma eğrileri.</span>
          <span>Yatay: kredi yaşı. Koyu ton: 60. aya kadar daha çok batan kuşak.</span>
        </p>
      </section>

      <AkisBolumu
        gorseller={[
          <VeriDurumu durum={kusaklar}>{(k) => <VeriGorseli kusaklar={k} />}</VeriDurumu>,
          <VeriDurumu durum={ornek}>{(o) => <KrediAyGorseli seriler={o} />}</VeriDurumu>,
          <VeriDurumu durum={metrikler}>{(m) => <ModelGorseli metrikler={m} />}</VeriDurumu>,
          <VeriDurumu durum={metrikler}>{(m) => <KalibrasyonGorseli metrikler={m} />}</VeriDurumu>,
          <VeriDurumu durum={senaryolar}>
            {(x) => (
              <figure className="sema-notlu">
                <StresGorseli senaryolar={x} />
                <figcaption>
                  Izgara noktaları; raporun şiddetli senaryosu 5/−25 tam portföyle hesaplandı.
                </figcaption>
              </figure>
            )}
          </VeriDurumu>,
        ]}
      />

      <section className="bolum-tas">
        <div className="bolum-ic">
          <div className="bolum-bas" data-belir>
            <h2>Model karşılaştırması</h2>
            <p>
              Üç model, aynı özellikler ve ağırlıklarla. Doğrulama: 2009 kredileri; test: 2010–2012 kredileri (bir
              kez açıldı, modeller dondurulmuş).
            </p>
          </div>
          <div className="kart" data-belir>
            <VeriDurumu durum={metrikler}>{(m) => <MetrikTablosu metrikler={m} />}</VeriDurumu>
          </div>
          <div className="not" data-belir>
            <strong>Araştırma prototipi.</strong> Model 2005–2012 yıllarında verilen Fannie Mae kredileriyle
            eğitildi ve değerlendirildi (gözlem Şubat 2020'de kesiliyor). Sonuçlar bu dönemin koşullarını yansıtır;
            bugünkü krediler için doğrudan kullanılamaz.
          </div>
        </div>
      </section>
    </div>
  );
}
