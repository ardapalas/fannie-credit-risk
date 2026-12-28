import { useState, type FormEvent, type ReactNode } from "react";
import { api } from "../api/endpoints";
import type { DegerlendirmeSonucu, KrediGirdisi, SecenekYaniti } from "../api/types";
import { HataKutusu, VeriDurumu, Yukleniyor } from "../components/Durum";
import { EtkenGrafigi } from "../components/EtkenGrafigi";
import { RiskNote } from "../components/RiskNote";
import { SenaryoGrafigi } from "../components/SenaryoGrafigi";
import { StatKart } from "../components/StatKart";
import { yuzde } from "../bicim";
import { PROFILES, randomLoan } from "../domain/sampleLoans";
import { useApi } from "../hooks/useApi";

type Form = Record<keyof KrediGirdisi, string>;
type Alan = { ad: keyof KrediGirdisi; etiket: string; tur: "sayi" | "secim" | "ay"; adim?: number; bos?: boolean; ipucu?: string };

const GRUPLAR: { baslik: string; alanlar: Alan[] }[] = [
  {
    baslik: "Borçlu",
    alanlar: [
      { ad: "kredi_skoru", etiket: "Kredi skoru", tur: "sayi" },
      { ad: "borclu_sayisi", etiket: "Borçlu sayısı", tur: "sayi" },
      { ad: "ortak_borclu_skoru", etiket: "Ortak borçlu skoru", tur: "sayi", bos: true, ipucu: "Yalnız 2+ borçlu" },
      { ad: "borc_gelir", etiket: "Borç / gelir (%)", tur: "sayi", adim: 0.1, bos: true, ipucu: "Boş bırakılabilir" },
      { ad: "ilk_ev", etiket: "İlk ev alıcısı", tur: "secim" },
    ],
  },
  {
    baslik: "Kredi",
    alanlar: [
      { ad: "faiz", etiket: "Faiz (%)", tur: "sayi", adim: 0.001 },
      { ad: "tutar", etiket: "Tutar (USD)", tur: "sayi", adim: 1000 },
      { ad: "vade", etiket: "Vade (ay)", tur: "sayi" },
      { ad: "ltv", etiket: "LTV (%)", tur: "sayi", adim: 0.1 },
      { ad: "cltv", etiket: "CLTV (%)", tur: "sayi", adim: 0.1, bos: true, ipucu: "Boşsa LTV" },
      { ad: "kredi_amaci", etiket: "Kredi amacı", tur: "secim" },
      { ad: "kanal", etiket: "Kanal", tur: "secim" },
      { ad: "mi_yuzdesi", etiket: "Sigorta yüzdesi (%)", tur: "sayi", adim: 0.1, bos: true, ipucu: "LTV ≤ 80 ise 0" },
      { ad: "mi_tipi", etiket: "Sigorta tipi", tur: "secim" },
    ],
  },
  {
    baslik: "Konut",
    alanlar: [
      { ad: "eyalet", etiket: "Eyalet", tur: "secim" },
      { ad: "konut_tipi", etiket: "Konut tipi", tur: "secim" },
      { ad: "oturma_durumu", etiket: "Oturma durumu", tur: "secim" },
    ],
  },
  {
    baslik: "Varsayımlar",
    alanlar: [
      { ad: "degerlendirme_ay", etiket: "Değerlendirme ayı", tur: "ay", ipucu: "Makro koşullar bu ayda sabit" },
      { ad: "issizlik_artis", etiket: "İşsizlik şoku (puan)", tur: "sayi", adim: 0.5 },
      { ad: "ev_fiyati_degisim", etiket: "Ev fiyatı şoku (%)", tur: "sayi", adim: 1 },
      { ad: "faiz_degisim", etiket: "Faiz şoku (puan)", tur: "sayi", adim: 0.25 },
    ],
  },
];
const SAYISAL = new Set(GRUPLAR.flatMap((g) => g.alanlar.filter((a) => a.tur === "sayi").map((a) => a.ad)));

function bosForm(s: SecenekYaniti): Form {
  const f = Object.fromEntries(GRUPLAR.flatMap((g) => g.alanlar.map((a) => [a.ad, ""]))) as Form;
  return { ...f, ilk_ev: "U", mi_tipi: "yok", degerlendirme_ay: s.makro_aylar.varsayilan,
           issizlik_artis: "0", ev_fiyati_degisim: "0", faiz_degisim: "0" };
}

function loanToForm(loan: KrediGirdisi): Form {
  return Object.fromEntries(Object.entries(loan).map(([k, v]) => [k, v === null ? "" : String(v)])) as Form;
}

function formdanGirdi(f: Form): KrediGirdisi {
  const g: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(f)) {
    g[k] = SAYISAL.has(k as keyof KrediGirdisi) ? (v === "" ? null : Number(v)) : v;
  }
  if (Number(f.borclu_sayisi) < 2) g.ortak_borclu_skoru = null;
  return g as unknown as KrediGirdisi;
}

/** Iki girdi ayni mi (anahtar sirasindan bagimsiz): risk notunun "guncel degil" isareti icin */
function sameLoan(a: KrediGirdisi, b: KrediGirdisi): boolean {
  const keys = Object.keys(a) as (keyof KrediGirdisi)[];
  return keys.length === Object.keys(b).length && keys.every((k) => a[k] === b[k]);
}

export function KrediDegerlendirme() {
  const secenekler = useApi((s) => api.krediSecenekleri(s), "kredi-secenekleri");
  return (
    <>
      <div className="sayfa-basi">
        <h1>Kredi değerlendirme</h1>
        <p>
          Bir kredinin başlangıç bilgilerini girin; dondurulmuş kalibre LightGBM modeli 60 ay boyunca aylık batma ve
          erken kapanış olasılıklarını üretir ve riski en çok etkileyen özellikleri gösterir. Girilen kredi saklanmaz.
        </p>
      </div>
      <VeriDurumu durum={secenekler}>{(s) => <Degerlendirici s={s} />}</VeriDurumu>
    </>
  );
}

function Degerlendirici({ s }: { s: SecenekYaniti }) {
  const [form, setForm] = useState<Form>(() => bosForm(s));
  const [sonuc, setSonuc] = useState<DegerlendirmeSonucu>();
  // Ekrandaki sonucun girdisi (risk notu bununla istenir) ve sonucun sirasi (yeni sonuc -> not sifirlanir)
  const [shown, setShown] = useState<{ loan: KrediGirdisi; id: number }>();
  const [hata, setHata] = useState<Error>();
  const [yukleniyor, setYukleniyor] = useState(false);
  const degistir = (ad: keyof KrediGirdisi, v: string) => setForm((f) => ({ ...f, [ad]: v }));

  const currentLoan = formdanGirdi(form);

  const gonder = async (e: FormEvent) => {
    e.preventDefault();
    setYukleniyor(true);
    setHata(undefined);
    try {
      const loan = formdanGirdi(form);
      setSonuc(await api.krediDegerlendir(loan));
      setShown((p) => ({ loan, id: (p?.id ?? 0) + 1 }));
    } catch (err) {
      setHata(err instanceof Error ? err : new Error(String(err)));
    } finally {
      setYukleniyor(false);
    }
  };

  const secenekListesi = (ad: keyof KrediGirdisi) =>
    ad === "eyalet"
      ? s.eyaletler.map((e) => ({ kod: e, ad: e }))
      : (s.kodlar[ad as keyof SecenekYaniti["kodlar"]] ?? []);

  return (
    <>
      <form className="kart" onSubmit={gonder} noValidate={false}>
        <div className="form-ust" role="group" aria-label="Örnekle doldur">
          <span>Örnekle doldur:</span>
          {PROFILES.map((p) => (
            <button key={p.id} type="button" className="dugme" aria-pressed={sameLoan(currentLoan, p.loan)}
              onClick={() => setForm(loanToForm(p.loan))}>
              {p.label}
            </button>
          ))}
          <button type="button" className="dugme" onClick={() => setForm(loanToForm(randomLoan(s)))}>
            Rastgele örnek
          </button>
          <span className="kucuk ikincil">Bütün örnekler sentetiktir; gerçek bir kredi değildir.</span>
        </div>
        <div className="form-gruplari">
          {GRUPLAR.map((g) => (
            <fieldset key={g.baslik} className="form-grubu">
              <legend>{g.baslik}</legend>
              {g.alanlar.map((a) => {
                const aralik = s.araliklar[a.ad];
                const kapali = a.ad === "ortak_borclu_skoru" && Number(form.borclu_sayisi) < 2;
                const kimlik = `alan-${a.ad}`;
                return (
                  <label key={a.ad} className="form-alan" htmlFor={kimlik}>
                    <span>
                      {a.etiket}
                      {a.ipucu && <span className="ikincil kucuk"> · {a.ipucu}</span>}
                    </span>
                    {a.tur === "secim" ? (
                      <select id={kimlik} required value={form[a.ad]} onChange={(e) => degistir(a.ad, e.target.value)}>
                        <option value="" disabled>Seçin</option>
                        {secenekListesi(a.ad).map((o) => (
                          <option key={o.kod} value={o.kod}>
                            {o.kod === o.ad ? o.kod : `${o.kod} · ${o.ad}`}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        id={kimlik}
                        type={a.tur === "ay" ? "month" : "number"}
                        inputMode={a.tur === "sayi" ? "decimal" : undefined}
                        required={!a.bos}
                        disabled={kapali}
                        min={a.tur === "ay" ? s.makro_aylar.ilk : aralik?.en_az}
                        max={a.tur === "ay" ? s.makro_aylar.son : aralik?.en_cok}
                        step={a.adim ?? 1}
                        value={kapali ? "" : form[a.ad]}
                        onChange={(e) => degistir(a.ad, e.target.value)}
                      />
                    )}
                  </label>
                );
              })}
            </fieldset>
          ))}
        </div>
        <div className="form-alt">
          <button type="submit" className="dugme dugme-birincil" disabled={yukleniyor}>
            {yukleniyor ? "Hesaplanıyor…" : "Değerlendir"}
          </button>
        </div>
      </form>

      {yukleniyor && !sonuc && <Yukleniyor metin="Model çalışıyor…" />}
      {hata && <div style={{ marginTop: "1rem" }}><HataKutusu hata={hata} /></div>}
      {sonuc && shown && (
        <Sonuc
          s={sonuc}
          riskNote={
            <RiskNote key={shown.id} loan={shown.loan} stale={!sameLoan(currentLoan, shown.loan)} busy={yukleniyor} />
          }
        />
      )}
    </>
  );
}

function Sonuc({ s, riskNote }: { s: DegerlendirmeSonucu; riskNote: ReactNode }) {
  const egri = s.egri.map((e) => ({ ay: e.ay, batma: e.batma, erken: e.erken, acik: e.acik }));
  return (
    <section aria-live="polite">
      <div className="izgara izgara-3" style={{ marginTop: "1rem" }}>
        {s.ozet.map((o) => (
          <StatKart
            key={o.ay}
            etiket={`${o.ay}. ay birikimli batma`}
            deger={yuzde(o.batma, 2)}
            not={`Erken kapanış ${yuzde(o.erken, 1)}`}
          />
        ))}
      </div>

      {s.uyarilar.length > 0 && (
        <div className="uyari-kutu" role="note">
          <strong>Uyarılar</strong>
          <ul>
            {s.uyarilar.map((u) => <li key={u}>{u}</li>)}
          </ul>
        </div>
      )}

      <div className="kart" style={{ marginTop: "1.25rem" }}>
        <h2>60 aylık birikimli olasılıklar</h2>
        <div className="izgara izgara-2">
          <SenaryoGrafigi olay="batma" secili={egri} baz={[]} bazMi ufuk={60} seriAdi="Bu kredi"
            xEtiketi={`Kredi ayı (1 = ${s.varsayimlar.degerlendirme_ay})`} />
          <SenaryoGrafigi olay="erken" secili={egri} baz={[]} bazMi ufuk={60} seriAdi="Bu kredi"
            xEtiketi={`Kredi ayı (1 = ${s.varsayimlar.degerlendirme_ay})`} />
        </div>
      </div>

      <div className="kart">
        <h2>Riski en çok etkileyen özellikler ({s.aciklama.ay}. ay)</h2>
        <p className="kucuk ikincil">{s.aciklama.birim}</p>
        <EtkenGrafigi etkenler={s.aciklama.etkenler} />
      </div>

      {riskNote}

      <div className="not" style={{ marginTop: "1rem" }}>
        <strong>{s.not}</strong> Makro koşullar {s.varsayimlar.degerlendirme_ay} seviyesinde sabit tutulur; şoklar ilk{" "}
        {s.varsayimlar.gecis_ay} ayda doğrusal uygulanır. Yarışan riskler: her ay kredi ya batar, ya erken kapanır ya da
        devam eder.
      </div>
    </section>
  );
}
