import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Etken } from "../api/types";
import { guzelTikler } from "../bicim";
import { useRenkler } from "../tema/Tema";
import { Lejant } from "./Lejant";

const bicim = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(2).replace(".", ",")}`;

function useDarEkran(sinir = 640) {
  const [dar, setDar] = useState(() => window.matchMedia?.(`(max-width: ${sinir}px)`).matches ?? false);
  useEffect(() => {
    const mq = window.matchMedia?.(`(max-width: ${sinir}px)`);
    if (!mq) return;
    const dinle = () => setDar(mq.matches);
    mq.addEventListener("change", dinle);
    return () => mq.removeEventListener("change", dinle);
  }, [sinir]);
  return dar;
}

/** En etkili ozellikler: yatay cubuk, sifirdan saga riski artiran, sola azaltan.
 *  Deger kategori etiketinde yazili (cubuk ucunda eksen etiketiyle cakismasin; acik temada azaltan
 *  renginin kontrasti 3:1 alti oldugu icin gorunur deger zorunlu). */
export function EtkenGrafigi({ etkenler }: { etkenler: Etken[] }) {
  const r = useRenkler();
  const dar = useDarEkran();
  const veri = etkenler.map((e) => ({ ...e, etiket: `${e.ad} (${e.deger}) · ${bicim(e.katki)}` }));
  // Sifir etrafinda simetrik, yuvarlak eksen isaretleri
  const sag = guzelTikler(Math.max(...etkenler.map((e) => Math.abs(e.katki)), 0.1), dar ? 3 : 4);
  const tikler = [...sag.slice(1).reverse().map((t) => -t), ...sag];
  const sinir = sag[sag.length - 1];
  return (
    <>
      <Lejant
        ogeler={[
          { ad: "Riski artırır", renk: r.artiran },
          { ad: "Riski azaltır", renk: r.azaltan },
        ]}
      />
      <ResponsiveContainer width="100%" height={Math.max(220, veri.length * (dar ? 40 : 36))}>
        <BarChart data={veri} layout="vertical" margin={{ top: 4, right: 12, bottom: 4, left: 4 }} barCategoryGap={6}>
          <CartesianGrid horizontal={false} stroke={r.izgara} />
          <XAxis
            type="number"
            domain={[-sinir, sinir]}
            ticks={tikler}
            tickFormatter={(v: number) => bicim(v)}
            tick={{ fill: r.soluk, fontSize: 11 }}
            axisLine={{ stroke: r.eksen }}
            tickLine={false}
          />
          <YAxis
            type="category"
            dataKey="etiket"
            width={dar ? 150 : 270}
            tick={{ fill: r.ikincil, fontSize: dar ? 10 : 12 }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            cursor={{ fill: r.izgara, opacity: 0.5 }}
            contentStyle={{ background: r.zemin, border: `1px solid ${r.eksen}`, borderRadius: 6, color: r.murekkep }}
            formatter={(v: number) => [bicim(v), "Ham skora katkı"]}
          />
          <ReferenceLine x={0} stroke={r.eksen} strokeWidth={1.5} />
          <Bar dataKey="katki" radius={4} isAnimationActive={false}>
            {veri.map((e) => (
              <Cell key={e.ozellik} fill={e.katki >= 0 ? r.artiran : r.azaltan} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </>
  );
}
