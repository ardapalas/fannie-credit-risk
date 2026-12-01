import { useEffect, useState } from "react";

export interface HeroMetrik {
  etiket: string;
  deger: string;
  not: string;
  ekler: { ad: string; deger: string }[];
}

const SURE = 5500;

/** Dort metrik arasinda donen kart. Butun degerler alttaki dugmelerde de yazili: bilgi donuse bagli degil. */
export function HeroKart({ metrikler }: { metrikler: HeroMetrik[] }) {
  const [secili, setSecili] = useState(0);
  const [oynuyor, setOynuyor] = useState(() => !window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [uzerinde, setUzerinde] = useState(false);

  useEffect(() => {
    if (!oynuyor || uzerinde) return;
    const z = setTimeout(() => setSecili((s) => (s + 1) % metrikler.length), SURE);
    return () => clearTimeout(z);
  }, [oynuyor, uzerinde, secili, metrikler.length]);

  const m = metrikler[secili];
  return (
    <div
      className="hero-kart"
      onMouseEnter={() => setUzerinde(true)}
      onMouseLeave={() => setUzerinde(false)}
      onFocus={() => setUzerinde(true)}
      onBlur={() => setUzerinde(false)}
    >
      <div className="hero-kart-ic" key={secili}>
        <div className="hero-deger">{m.deger}</div>
        <p className="hero-aciklama">
          <strong>{m.etiket}</strong>
          <span>{m.not}</span>
        </p>
        <dl className="hero-ekler">
          {m.ekler.map((e) => (
            <div key={e.ad}>
              <dt>{e.ad}</dt>
              <dd>{e.deger}</dd>
            </div>
          ))}
        </dl>
      </div>
      <div className="hero-secim" role="group" aria-label="Temel sayılar">
        {metrikler.map((x, i) => (
          <button
            key={x.etiket}
            type="button"
            aria-pressed={i === secili}
            onClick={() => {
              setSecili(i);
              setOynuyor(false);
            }}
          >
            <span>{x.etiket}</span> <strong>{x.deger}</strong>
          </button>
        ))}
        <button
          type="button"
          className="hero-durdur"
          aria-label={oynuyor ? "Kart geçişini durdur" : "Kart geçişini başlat"}
          onClick={() => setOynuyor((o) => !o)}
        >
          <svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">
            {oynuyor ? (
              <path d="M3.5 2v8M8.5 2v8" stroke="currentColor" strokeWidth="2" />
            ) : (
              <path d="M3 1.5v9l7-4.5z" fill="currentColor" />
            )}
          </svg>
        </button>
      </div>
    </div>
  );
}
