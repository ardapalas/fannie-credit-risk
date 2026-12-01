import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { useLayoutEffect } from "react";

gsap.registerPlugin(ScrollTrigger);

/** Lenis: sadece bu hook'u cagiran sayfada (Genel bakis); hareket azaltmada kapali, sayfa kapaninca yok edilir. */
export function useYumusakKaydirma() {
  useLayoutEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const lenis = new Lenis({ lerp: 0.14 });
    const ilerle = (zaman: number) => lenis.raf(zaman * 1000);
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add(ilerle);
    gsap.ticker.lagSmoothing(0);
    return () => {
      gsap.ticker.remove(ilerle);
      gsap.ticker.lagSmoothing(500, 33);
      lenis.destroy();
    };
  }, []);
}
