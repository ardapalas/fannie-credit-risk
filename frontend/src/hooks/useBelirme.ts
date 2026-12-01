import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useLayoutEffect, type RefObject } from "react";

gsap.registerPlugin(ScrollTrigger);

/** [data-belir] bloklari goruse girince bir kez, sirayla netlesir. `anahtar` degisince (veri gelince) olculer yenilenir. */
export function useBelirme(kok: RefObject<HTMLElement>, anahtar: string) {
  useLayoutEffect(() => {
    const el = kok.current;
    if (!el) return;
    const mm = gsap.matchMedia(el);
    mm.add("(prefers-reduced-motion: no-preference)", () => {
      const ogeler = gsap.utils.toArray<HTMLElement>(el.querySelectorAll("[data-belir]"));
      gsap.set(ogeler, { opacity: 0, y: 28 });
      ScrollTrigger.batch(ogeler, {
        start: "top 90%",
        once: true,
        onEnter: (grup) => gsap.to(grup, { opacity: 1, y: 0, duration: 0.9, ease: "expo.out", stagger: 0.12 }),
      });
    });
    return () => mm.revert();
  }, [kok]);

  useLayoutEffect(() => {
    ScrollTrigger.refresh();
  }, [anahtar]);
}
