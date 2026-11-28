import { useEffect, useState } from "react";

/** Segundos inteiros desde que `active` ficou verdadeiro; deixa visível uma espera em andamento. */
export function useElapsedSeconds(active: boolean): number {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    if (!active) return;
    const startedAt = Date.now();
    // 250 ms em vez de 1 s: o contador vira logo que o segundo passa. Com 1 s, a leitura
    // pode cair um pouco antes da virada, e o número atrasaria até 1 s.
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - startedAt) / 1000)), 250);
    return () => clearInterval(timer);
  }, [active]);
  return seconds;
}
