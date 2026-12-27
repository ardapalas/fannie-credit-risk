import { gsap } from "gsap";
import { useEffect, useRef, useState } from "react";
import type { VintageSerisi } from "../../api/types";
import { eksenYuzde, yuzde } from "../../bicim";
import { useRenkler } from "../../tema/Tema";

const ALT = 24; // yas etiketleri
const UST = 28; // en yuksek egrinin secili etiketi (egrinin 10 px ustunde) kesilmesin
const ORTAK_YAS = 60; // ton: butun kusaklarin gozlendigi bir yasta karsilastirilir

const degerAt = (s: VintageSerisi, yas: number) => s.noktalar.find((n) => n.yas === yas)?.deger ?? 0;
const sonNokta = (s: VintageSerisi) => s.noktalar[s.noktalar.length - 1];

/** Hero: butun kusaklarin gercek birikimli batma egrileri. Yatay: kredi yasi, dikey: birikimli batma.
 *  Cizilerek belirir (CSS); hareket azaltmada dogrudan cizili durur. */
export function KusakEgrileri({ seriler }: { seriler: VintageSerisi[] }) {
  const r = useRenkler();
  const kap = useRef<HTMLDivElement>(null);
  const [boyut, setBoyut] = useState<{ w: number; h: number }>();
  const [aktif, setAktif] = useState<string>();

  useEffect(() => {
    const el = kap.current;
    if (!el) return;
    const g = new ResizeObserver(([e]) => setBoyut({ w: e.contentRect.width, h: e.contentRect.height }));
    g.observe(el);
    return () => g.disconnect();
  }, []);

  const egriler = seriler.filter((s) => s.olay === "batti" && s.seri === "gercek" && s.noktalar.length > 0);
  if (egriler.length === 0) return <div className="kusak-egrileri" ref={kap} />;
  const enCok = Math.max(...egriler.map((s) => sonNokta(s).deger));
  const enYasli = Math.max(...egriler.map((s) => sonNokta(s).yas));
  const enRiskli = Math.max(...egriler.map((s) => degerAt(s, ORTAK_YAS)));
  const ton = gsap.utils.interpolate([r.harita[0], r.harita[2], r.harita[4]]);

  const w = boyut?.w ?? 0;
  const h = boyut?.h ?? 0;
  const genis = w > 700;
  const x = (yas: number) => (yas / enYasli) * w;
  const y = (d: number) => h - ALT - (d / enCok) * (h - ALT - UST);
  const yol = (s: VintageSerisi) =>
    s.noktalar.map((n, i) => `${i ? "L" : "M"}${x(n.yas).toFixed(1)} ${y(n.deger).toFixed(1)}`).join("");

  const zirve = egriler.reduce((a, b) => (sonNokta(b).deger > sonNokta(a).deger ? b : a));
  const sonrakiler = egriler.filter((s) => s.bolum !== "egitim"); // 2009-2012
  const secili = egriler.find((s) => s.ceyrek === aktif);
  const adimlar = [0.05, 0.1, 0.15].filter((d) => d < enCok);
  const yaslar = Array.from({ length: Math.floor(enYasli / 24) }, (_, i) => (i + 1) * 24).filter(
    (a) => genis || a % 48 === 0,
  );

  return (
    <div className="kusak-egrileri" ref={kap}>
      {boyut && (
        <svg
          width={w}
          height={h}
          role="img"
          aria-label={`${egriler.length} kuşağın birikimli batma eğrileri. En yüksek: ${zirve.ceyrek}, ${yuzde(sonNokta(zirve).deger)}.`}
          onMouseLeave={() => setAktif(undefined)}
        >
          {adimlar.map((d) => (
            <g key={d}>
              <path d={`M0 ${y(d)}H${w}`} stroke={r.eksen} strokeOpacity={0.55} />
              <text x={genis ? 24 : 16} y={y(d) - 6}>
                {eksenYuzde(d)}
              </text>
            </g>
          ))}
          <path d={`M0 ${y(0)}H${w}`} stroke={r.eksen} />
          {yaslar.map((a) => (
            <text key={a} x={x(a)} y={h - 6} textAnchor="middle">
              {a === yaslar[0] ? `${a}. ay` : a}
            </text>
          ))}
          {egriler.map((s, i) => (
            <path
              key={s.ceyrek}
              className="kusak-cizgi"
              style={{ animationDelay: `${0.15 + i * 0.06}s` }}
              d={yol(s)}
              pathLength={1}
              fill="none"
              stroke={ton(degerAt(s, ORTAK_YAS) / enRiskli)}
              strokeWidth={1.4}
              strokeOpacity={aktif && aktif !== s.ceyrek ? 0.35 : 1}
            />
          ))}
          <g className="kusak-etiket" opacity={secili ? 0.35 : 1}>
            <text x={x(sonNokta(zirve).yas) + 8} y={y(sonNokta(zirve).deger) + 4}>
              {zirve.ceyrek}
            </text>
            <text x={x(96)} y={y(Math.max(...sonrakiler.map((s) => degerAt(s, 96)))) - 9} textAnchor="middle">
              {sonrakiler[0]?.ceyrek.slice(0, 4)}–{sonrakiler[sonrakiler.length - 1]?.ceyrek.slice(0, 4)}
            </text>
          </g>
          {secili && (
            <>
              <path d={yol(secili)} fill="none" stroke={r.murekkep} strokeWidth={2} />
              <text className="kusak-secili" x={x(sonNokta(secili).yas) - 8} y={y(sonNokta(secili).deger) - 10} textAnchor="end">
                {secili.ceyrek} · {sonNokta(secili).yas}. ay {yuzde(sonNokta(secili).deger)}
              </text>
            </>
          )}
          {egriler.map((s) => (
            <path
              key={s.ceyrek}
              d={yol(s)}
              fill="none"
              stroke="transparent"
              strokeWidth={9}
              pointerEvents="stroke"
              onMouseEnter={() => setAktif(s.ceyrek)}
            />
          ))}
        </svg>
      )}
    </div>
  );
}
