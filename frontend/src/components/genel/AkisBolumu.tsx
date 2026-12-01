import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useLayoutEffect, useRef, type ReactNode } from "react";

gsap.registerPlugin(ScrollTrigger);

// Metinler README ve notlar.txt'den.
const ADIMLAR: { ad: string; metin: string[] }[] = [
  {
    ad: "Veri",
    metin: [
      "Fannie Mae'nin 2005Q1–2012Q4 arasındaki 32 çeyreğinde verilen kredilerden, her çeyreğin %5'i alınır. İşsizlik, ev fiyat endeksi ve 30 yıllık faiz FRED'den eklenir.",
      "Gözlem Şubat 2020'de kesilir; böylece COVID ertelemeleri batma sayılmaz.",
    ],
  },
  {
    ad: "Kredi-ay tablosu",
    metin: [
      "Her kredi, olay ayına kadar her ay için bir satıra dönüşür: devam, battı ya da erken kapattı.",
      "Batma, gecikmenin ilk kez 90 gün veya üzerine çıktığı aydır; bu aşamaya gelmeden zararla kapanan kredilerde kapanış ayıdır.",
    ],
  },
  {
    ad: "Model",
    metin: [
      "Lojistik regresyon, LightGBM ve sinir ağı aynı özellikler ve ağırlıklarla eğitilir. Eğitim 2005–2008, doğrulama 2009, test 2010–2012 kredileridir.",
      "Nihai model LightGBM. Test bir kez açıldı, modeller donduruldu.",
    ],
  },
  {
    ad: "Kalibrasyon",
    metin: [
      "Kriz yıllarından öğrenen modeller 2009 kredilerinde fazla tahmin yapıyordu. Platt ölçekleme, batma ve erken kapanış için ayrı ayrı 2009'un tamamında öğrenildi.",
      "Dönüşüm monoton: risk sırası değişmez, olasılıkların seviyesi düzelir.",
    ],
  },
  {
    ad: "Stres testi",
    metin: [
      "Ocak 2010'da açık olan portföye işsizlik, ev fiyatı ve faiz şokları verilir. Şoklar 12 ayda doğrusal uygulanır, sonra sabit kalır.",
      "Sonuç, 36 ay boyunca birikimli batma ve erken kapanıştır.",
    ],
  },
];

// tema.css'teki sabit sahne sorgusuyla AYNI olmali
const SABIT = "(min-width: 961px) and (min-height: 640px) and (prefers-reduced-motion: no-preference)";

/** Sahne CSS sticky ile sabitlenir (ScrollTrigger pin'i DOM'u sarmaladigi icin React ile kullanilmadi);
 *  GSAP yalniz ilerlemeyi surer. Dar ekranda ve hareket azaltmada normal akis. */
export function AkisBolumu({ gorseller }: { gorseller: ReactNode[] }) {
  const kok = useRef<HTMLElement>(null);

  useLayoutEffect(() => {
    const el = kok.current;
    if (!el) return;
    const mm = gsap.matchMedia(el);
    mm.add(SABIT, () => {
      const sec = gsap.utils.selector(el);
      const kartlar = sec(".akis-kart");
      const metinler = sec(".akis-metin");
      const isaretler = sec(".akis-liste i"); // secili adimin cizgisi
      const zeminler = sec(".akis-zemin");

      gsap.set(kartlar.slice(1), { yPercent: 160 });
      gsap.set(metinler.slice(1), { opacity: 0, y: 24 });
      gsap.set(isaretler.slice(1), { scaleX: 0 });
      gsap.set(zeminler.slice(1), { opacity: 0 });

      const tl = gsap.timeline({
        defaults: { ease: "none" },
        scrollTrigger: { trigger: el, start: "top top", end: "bottom bottom", scrub: true, invalidateOnRefresh: true },
      });
      for (let i = 1; i < kartlar.length; i++) {
        const t = i - 1 + 0.2; // ilk adim da okunacak kadar dursun
        tl.to(kartlar[i], { yPercent: 0, duration: 0.7, ease: "power1.out" }, t);
        for (let j = 0; j < i; j++) {
          const d = i - j;
          tl.to(kartlar[j], { y: -11 * d, scale: 1 - 0.035 * d, duration: 0.7 }, t);
        }
        tl.to(metinler[i - 1], { opacity: 0, y: -18, duration: 0.18 }, t + 0.15);
        tl.to(metinler[i], { opacity: 1, y: 0, duration: 0.25 }, t + 0.36);
        tl.to(isaretler[i], { scaleX: 1, duration: 0.5 }, t + 0.1);
        tl.to(zeminler[i], { opacity: 1, duration: 0.5 }, t + 0.1);
      }
      tl.to({}, { duration: 0.35 }); // son adim okunacak kadar kalsin
    });
    return () => mm.revert();
  }, []);

  return (
    <section className="akis" ref={kok} aria-labelledby="akis-baslik">
      <div className="akis-sahne">
        <div className="akis-zeminler" aria-hidden="true">
          {ADIMLAR.map((a, i) => (
            <div key={a.ad} className={`akis-zemin akis-zemin-${i}`} />
          ))}
        </div>
        <div className="akis-ic">
          <div className="akis-bas">
            <h2 id="akis-baslik">Ham veriden stres testine</h2>
            <ol className="akis-liste" aria-hidden="true">
              {ADIMLAR.map((a) => (
                <li key={a.ad}>
                  <i />
                  {a.ad}
                </li>
              ))}
            </ol>
          </div>
          {ADIMLAR.map(({ ad, metin }, i) => (
            <article className="akis-adim" key={ad}>
              <div className={`akis-kart akis-kart-${i}`}>
                <h3>
                  <span className="akis-no">{i + 1}</span>
                  {ad}
                </h3>
                <div className="akis-kagit">{gorseller[i]}</div>
              </div>
              <div className="akis-metin">
                {metin.map((m) => (
                  <p key={m}>{m}</p>
                ))}
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
