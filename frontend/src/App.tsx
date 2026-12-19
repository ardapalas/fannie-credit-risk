import { lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Yerlesim } from "./components/Yerlesim";
import { AskProvider } from "./context/AskContext";

// Sayfalar ayri parca: Recharts, harita verisi ve GSAP sadece gereken sayfada iner
const GenelBakis = lazy(() => import("./pages/GenelBakis").then((m) => ({ default: m.GenelBakis })));
const Harita = lazy(() => import("./pages/Harita").then((m) => ({ default: m.Harita })));
const KrediDegerlendirme = lazy(() =>
  import("./pages/KrediDegerlendirme").then((m) => ({ default: m.KrediDegerlendirme })),
);
const Kusaklar = lazy(() => import("./pages/Kusaklar").then((m) => ({ default: m.Kusaklar })));
const Senaryo = lazy(() => import("./pages/Senaryo").then((m) => ({ default: m.Senaryo })));

export function App() {
  return (
    // Soru-cevap state'i router'in DISINDA: sayfa degisince sohbet gecmisi silinmez
    <AskProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Yerlesim />}>
            <Route index element={<GenelBakis />} />
            <Route path="kusaklar" element={<Kusaklar />} />
            <Route path="harita" element={<Harita />} />
            <Route path="senaryo" element={<Senaryo />} />
            <Route path="kredi" element={<KrediDegerlendirme />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </AskProvider>
  );
}
