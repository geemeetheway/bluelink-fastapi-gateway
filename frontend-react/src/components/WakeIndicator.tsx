import { useEffect, useState } from "react";
import { PULL_THRESHOLD } from "../hooks/usePullDown";

interface Props {
  distance: number;
  waking: boolean;
}

/** Bandeau du haut : suit le geste, puis compte les secondes d'attente. */
export function WakeIndicator({ distance, waking }: Props) {
  if (waking) {
    return (
      <div className="wake">
        <span className="spinner" aria-hidden="true" />
        <span role="status">J'interroge la voiture…</span>
        <Elapsed />
      </div>
    );
  }
  if (distance === 0) return null;
  return (
    <div className="wake" style={{ height: distance }} aria-hidden="true">
      {distance >= PULL_THRESHOLD
        ? "Relâche pour interroger la voiture"
        : "Tire encore pour interroger la voiture"}
    </div>
  );
}

function Elapsed() {
  const [seconds, setSeconds] = useState(0);

  useEffect(() => {
    const start = Date.now();
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);

  return <span aria-hidden="true">{seconds} s</span>;
}
