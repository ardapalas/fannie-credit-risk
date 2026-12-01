import { RENKLER, type GrafikRenkleri } from "./renkler";

/** Tek (acik) tema. Hook olarak kaldi: grafik bilesenleri renkleri tek yerden alsin. */
export function useRenkler(): GrafikRenkleri {
  return RENKLER;
}
