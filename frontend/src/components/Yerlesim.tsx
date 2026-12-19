import { Suspense, useLayoutEffect } from "react";
import { NavLink, Outlet, useLocation, useNavigationType } from "react-router-dom";
import { Yukleniyor } from "./Durum";
import { AskButton } from "./ask/AskButton";
import { AskErrorPopup, AskPanel } from "./ask/AskPanel";

const SAYFALAR = [
  { yol: "/", ad: "Genel bakış" },
  { yol: "/kusaklar", ad: "Kuşaklar" },
  { yol: "/harita", ad: "Eyalet haritası" },
  { yol: "/senaryo", ad: "Senaryo analizi" },
  { yol: "/kredi", ad: "Kredi değerlendirme" },
];

export function Yerlesim() {
  const { pathname } = useLocation();
  const gezinme = useNavigationType();
  const genel = pathname === "/";

  // Genel bakis uzun bir sayfa: yeni sayfaya en ustten baslansin (geri/ileri tarayiciya birakilir)
  useLayoutEffect(() => {
    if (gezinme !== "POP") window.scrollTo(0, 0);
  }, [pathname, gezinme]);

  return (
    <div className={genel ? "kabuk kabuk-genel" : "kabuk"}>
      <a className="atla" href="#icerik">
        İçeriğe geç
      </a>
      <header className="ust">
        <div className="ust-ic">
          <NavLink to="/" className="marka">
            Kredi Riski <span>Fannie Mae 2005–2012</span>
          </NavLink>
          <nav className="menu" aria-label="Sayfalar">
            {SAYFALAR.map((s) => (
              <NavLink key={s.yol} to={s.yol} end className={({ isActive }) => (isActive ? "aktif" : "")}>
                {s.ad}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <main id="icerik" tabIndex={-1} className={genel ? "icerik-tam" : "icerik giris"}>
        <Suspense fallback={<Yukleniyor />}>
          <Outlet />
        </Suspense>
      </main>
      <footer className="alt">
        <div className="alt-ic">
          <p className="alt-marka">Kredi Riski</p>
          <p className="alt-metin">
            Araştırma prototipi. Model 2005–2012 Fannie Mae verisiyle eğitildi; gösterilen değerler
            toplulaştırılmıştır, tekil kredi bilgisi içermez. Kredi kararı için kullanılamaz.
          </p>
          <nav className="alt-menu" aria-label="Alt menü">
            {SAYFALAR.map((s) => (
              <NavLink key={s.yol} to={s.yol} end>
                {s.ad}
              </NavLink>
            ))}
          </nav>
        </div>
      </footer>
      {/* Soru-cevap: her sayfada sabit buton + panel; LLM hatasinda popup */}
      <AskButton />
      <AskPanel />
      <AskErrorPopup />
    </div>
  );
}
