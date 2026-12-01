// Akis bolumunun gorselleri. Butun degerler API'den (toplulastirilmis); elle sayi yazilmaz.
import type { ReactNode } from "react";
import type { KusakOzeti, ModelMetrigi, SenaryoSonucu, VintageSerisi } from "../../api/types";
import { eksenYuzde, MODEL_ADI, MODEL_SIRASI, ondalik, sayi, yuzde } from "../../bicim";
import { useRenkler } from "../../tema/Tema";

const Svg = ({ ad, ozet, children }: { ad: string; ozet: string; children: ReactNode }) => (
  <svg viewBox="0 0 420 240" className="sema" role="img" aria-label={`${ad}: ${ozet}`}>
    <text x={20} y={18}>
      {ad}
    </text>
    {children}
  </svg>
);

/** Ceyrek basina orneklemdeki kredi sayisi */
export function VeriGorseli({ kusaklar }: { kusaklar: KusakOzeti[] }) {
  const r = useRenkler();
  const enCok = Math.max(...kusaklar.map((k) => k.kredi_sayisi));
  const zirve = kusaklar.findIndex((k) => k.kredi_sayisi === enCok);
  const boy = (v: number) => (v / enCok) * 140;
  const en = 380 / kusaklar.length;
  const x = (i: number) => 20 + i * en;
  const ad = { egitim: "eğitim", dogrulama: "doğr.", test: "test" };
  return (
    <Svg ad="Çeyrek başına örneklemdeki kredi" ozet={`en çok ${kusaklar[zirve]?.ceyrek}, ${sayi(enCok)} kredi`}>
      {kusaklar.map((k, i) => (
        <rect
          key={k.ceyrek}
          x={x(i)}
          y={195 - boy(k.kredi_sayisi)}
          width={en - 2}
          height={boy(k.kredi_sayisi)}
          rx={2}
          fill={r.bolum[k.bolum]}
        />
      ))}
      <text x={x(zirve) + en / 2} y={195 - boy(enCok) - 6} textAnchor={zirve > 26 ? "end" : zirve < 4 ? "start" : "middle"}>
        {sayi(enCok)}
      </text>
      <path d="M20 195.5h380" stroke={r.eksen} />
      {(["egitim", "dogrulama", "test"] as const).map((b) => {
        const i = kusaklar.findIndex((k) => k.bolum === b);
        if (i < 0) return null;
        const yillar = kusaklar.filter((k) => k.bolum === b).map((k) => k.ceyrek.slice(0, 4));
        const [ilk, son] = [yillar[0], yillar[yillar.length - 1]];
        return (
          <g key={b}>
            <text x={x(i)} y={214}>
              {ad[b]}
            </text>
            <text x={x(i)} y={230} className="sema-soluk">
              {ilk === son ? ilk : `${ilk}–${son}`}
            </text>
          </g>
        );
      })}
    </Svg>
  );
}

/** Bir kusagin her yastaki durumu: batti / devam / erken kapatti (birikimli paylar) */
export function KrediAyGorseli({ seriler }: { seriler: VintageSerisi[] }) {
  const r = useRenkler();
  const noktalar = (olay: string) => seriler.find((s) => s.olay === olay && s.seri === "gercek")?.noktalar ?? [];
  const erken = new Map(noktalar("erken_kapatti").map((n) => [n.yas, n.deger]));
  const ortak = noktalar("batti").flatMap((n) => {
    const e = erken.get(n.yas);
    return e === undefined ? [] : [{ yas: n.yas, b: n.deger, e }];
  });
  if (ortak.length === 0) return null;
  const son = ortak[ortak.length - 1];
  const x = (a: number) => 58 + (a / son.yas) * 342;
  const y = (d: number) => 204 - d * 168;
  const cizgi = (f: (n: (typeof ortak)[number]) => number) =>
    ortak.map((n) => `${x(n.yas).toFixed(1)} ${y(f(n)).toFixed(1)}`).join("L");
  return (
    <Svg
      ad={`${seriler[0].ceyrek} kuşağı: her yaşta kredilerin durumu`}
      ozet={`${son.yas}. ayda battı ${yuzde(son.b)}, erken kapattı ${yuzde(son.e)}`}
    >
      <rect x={x(0)} y={y(1)} width={342} height={168} fill={r.izgara} />
      <path d={`M${x(0)} ${y(1)}L${cizgi((n) => 1 - n.e)}L${x(son.yas)} ${y(1)}Z`} fill={r.erken} />
      <path d={`M${x(0)} ${y(0)}L${cizgi((n) => n.b)}L${x(son.yas)} ${y(0)}Z`} fill={r.batma} />
      {[0, 0.5, 1].map((d) => (
        <text key={d} x={50} y={y(d) + 4} textAnchor="end" className="sema-soluk">
          {eksenYuzde(d)}
        </text>
      ))}
      <text x={x(son.yas) - 10} y={y(0.84)} textAnchor="end" className="sema-acik">
        erken kapattı
      </text>
      <text x={x(14)} y={y(0.5)}>
        devam
      </text>
      <text x={x(50)} y={y(0.21)}>
        battı
      </text>
      {[0, 48, 96, 144]
        .filter((a) => a <= son.yas)
        .map((a) => (
          <text key={a} x={x(a)} y={224} textAnchor="middle" className="sema-soluk">
            {a === 0 ? "0" : `${a}. ay`}
          </text>
        ))}
    </Svg>
  );
}

/** Uc modelin test AUC'leri */
export function ModelGorseli({ metrikler }: { metrikler: ModelMetrigi[] }) {
  const r = useRenkler();
  const bul = (model: string, metrik: string) =>
    metrikler.find((m) => m.model === model && m.metrik === metrik && m.bolum === "test" && m.durum === "sonra")?.deger;
  const x = (v: number) => 20 + ((v - 0.5) / 0.4) * 320;
  const satirlar = MODEL_SIRASI.map((model) => ({ model, batma: bul(model, "batma_auc"), erken: bul(model, "erken_auc") }));
  return (
    <Svg
      ad="Test AUC (0,5: rastgele sıralama)"
      ozet={satirlar.map((s) => `${MODEL_ADI[s.model]} batma ${s.batma === undefined ? "—" : ondalik(s.batma)}`).join(", ")}
    >
      {[0.5, 0.6, 0.7, 0.8, 0.9].map((v) => (
        <g key={v}>
          <path d={`M${x(v)} 34V208`} stroke={r.izgara} />
          <text x={x(v)} y={228} textAnchor="middle" className="sema-soluk">
            {ondalik(v, 1)}
          </text>
        </g>
      ))}
      {satirlar.map(({ model, batma, erken }, i) => {
        const y = 82 + i * 56;
        return (
          <g key={model}>
            <text x={20} y={y - 22}>
              {MODEL_ADI[model]}
            </text>
            {batma !== undefined && erken !== undefined && (
              <path d={`M${x(erken)} ${y}H${x(batma)}`} stroke={r.eksen} strokeWidth={2} />
            )}
            {erken !== undefined && (
              <>
                <circle cx={x(erken)} cy={y} r={6.5} fill={r.erken} stroke={r.zemin} strokeWidth={2} />
                <text x={x(erken) - 12} y={y + 4} textAnchor="end">
                  {i === 0 && "erken "}
                  {ondalik(erken)}
                </text>
              </>
            )}
            {batma !== undefined && (
              <>
                <circle cx={x(batma)} cy={y} r={6.5} fill={r.batma} stroke={r.zemin} strokeWidth={2} />
                <text x={x(batma) + 12} y={y + 4}>
                  {ondalik(batma)}
                  {i === 0 && " batma"}
                </text>
              </>
            )}
          </g>
        );
      })}
    </Svg>
  );
}

/** LightGBM, test: tahmin / gercek, kalibrasyon oncesi ve sonrasi */
export function KalibrasyonGorseli({ metrikler }: { metrikler: ModelMetrigi[] }) {
  const r = useRenkler();
  const bul = (metrik: string, durum: string) =>
    metrikler.find((m) => m.model === "LightGBM" && m.metrik === metrik && m.bolum === "test" && m.durum === durum)
      ?.deger ?? 0;
  const gruplar = [
    { ad: "batma", renk: r.batma, x: 78, once: bul("batma_t/g", "once"), sonra: bul("batma_t/g", "sonra") },
    { ad: "erken kapanış", renk: r.erken, x: 248, once: bul("erken_t/g", "once"), sonra: bul("erken_t/g", "sonra") },
  ];
  const enCok = Math.max(1.2, ...gruplar.flatMap((g) => [g.once, g.sonra]));
  const boy = (v: number) => (v / enCok) * 130;
  return (
    <Svg
      ad="LightGBM, test: tahmin / gerçek"
      ozet={gruplar.map((g) => `${g.ad} önce ${ondalik(g.once, 2)}, sonra ${ondalik(g.sonra, 2)}`).join("; ")}
    >
      {gruplar.map((g) => (
        <g key={g.ad}>
          {(["once", "sonra"] as const).map((d, i) => {
            const bx = g.x + i * 60;
            return (
              <g key={d}>
                <rect
                  x={bx}
                  y={190 - boy(g[d])}
                  width={50}
                  height={boy(g[d])}
                  rx={3}
                  fill={g.renk}
                  fillOpacity={d === "once" ? 0.45 : 1}
                />
                <text x={bx + 25} y={190 - boy(g[d]) - 7} textAnchor="middle">
                  {ondalik(g[d], 2)}
                </text>
                <text x={bx + 25} y={208} textAnchor="middle" className="sema-soluk">
                  {d === "once" ? "önce" : "sonra"}
                </text>
              </g>
            );
          })}
          <text x={g.x + 55} y={228} textAnchor="middle">
            {g.ad}
          </text>
        </g>
      ))}
      <path d="M44 190.5h352" stroke={r.eksen} />
      <path d={`M44 ${190 - boy(1)}h352`} stroke={r.murekkep} strokeDasharray="4 4" />
      <text x={38} y={194 - boy(1)} textAnchor="end">
        1,0
      </text>
    </Svg>
  );
}

/** Izgaradaki dort senaryonun birikimli batma egrileri */
export function StresGorseli({ senaryolar }: { senaryolar: SenaryoSonucu[] }) {
  const r = useRenkler();
  const son = (s: SenaryoSonucu) => s.egri[s.egri.length - 1].batma;
  const etiket = (s: SenaryoSonucu, i: number) =>
    i === 0 ? "baz" : `+${s.kullanilan.issizlik} / −%${Math.abs(s.kullanilan.ev_fiyati)}`;
  const { ufuk, gecis } = senaryolar[0];
  const enCok = Math.max(...senaryolar.map(son));
  const x = (ay: number) => 24 + (ay / ufuk) * 236;
  const y = (d: number) => 196 - (d / enCok) * 148;
  return (
    <Svg ad="Birikimli batma, dört senaryo" ozet={senaryolar.map((s, i) => `${etiket(s, i)} ${yuzde(son(s))}`).join("; ")}>
      <path d="M24 40V196.5H262" fill="none" stroke={r.eksen} />
      <path d={`M${x(gecis)} 40V196`} stroke={r.eksen} strokeDasharray="4 4" />
      {senaryolar.map((s, i) => (
        <g key={i}>
          <path
            d={`M${x(0)} ${y(0)}${s.egri.map((e) => `L${x(e.ay).toFixed(1)} ${y(e.batma).toFixed(1)}`).join("")}`}
            fill="none"
            stroke={r.harita[i + 1] ?? r.batma}
            strokeWidth={2.2}
          />
          <text x={268} y={y(son(s)) + 4}>
            {yuzde(son(s))}
          </text>
          <text x={318} y={y(son(s)) + 4} className="sema-soluk">
            {etiket(s, i)}
          </text>
        </g>
      ))}
      {[0, gecis, ufuk].map((a) => (
        <text key={a} x={x(a)} y={214} textAnchor="middle" className="sema-soluk">
          {a === ufuk ? `${a}. ay` : a}
        </text>
      ))}
      <text x={20} y={234} className="sema-soluk">
        etiket: işsizlik (puan) / ev fiyatı
      </text>
    </Svg>
  );
}
