import { useEffect, useEffectEvent, useState } from "react";

/** Distance affichée à partir de laquelle relâcher déclenche l'action, en pixels. */
export const PULL_THRESHOLD = 70;
const MAX_DISTANCE = 100;
/** La page suit le doigt à moitié, pour éviter un déclenchement par accident. */
const RESISTANCE = 0.5;

/**
 * Geste « tirer vers le bas » en haut de la page, au toucher seulement.
 * Retourne la distance tirée, 0 au repos.
 */
export function usePullDown(enabled: boolean, onRelease: () => void): number {
  const [distance, setDistance] = useState(0);
  const release = useEffectEvent(onRelease);

  useEffect(() => {
    if (!enabled) return;
    let startY: number | null = null;
    let pulled = 0;

    function reset() {
      startY = null;
      pulled = 0;
      setDistance(0);
    }

    function onStart(event: TouchEvent) {
      const single = event.touches.length === 1;
      startY = single && window.scrollY <= 0 ? event.touches[0].clientY : null;
    }

    function onMove(event: TouchEvent) {
      if (startY === null) return;
      if (event.touches.length !== 1 || window.scrollY > 0) {
        reset();
        return;
      }
      const delta = event.touches[0].clientY - startY;
      // Remplace le rechargement de page que certains navigateurs lient à ce geste.
      if (delta > 0 && event.cancelable) event.preventDefault();
      pulled = Math.min(Math.max(delta, 0) * RESISTANCE, MAX_DISTANCE);
      setDistance(pulled);
    }

    function onEnd() {
      const triggered = pulled >= PULL_THRESHOLD;
      reset();
      if (triggered) release();
    }

    window.addEventListener("touchstart", onStart, { passive: true });
    window.addEventListener("touchmove", onMove, { passive: false });
    window.addEventListener("touchend", onEnd);
    window.addEventListener("touchcancel", reset);
    return () => {
      window.removeEventListener("touchstart", onStart);
      window.removeEventListener("touchmove", onMove);
      window.removeEventListener("touchend", onEnd);
      window.removeEventListener("touchcancel", reset);
    };
  }, [enabled]);

  return distance;
}
