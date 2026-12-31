import { ArrowDown, LoaderCircle } from "lucide-react";
import { PULL_THRESHOLD } from "../hooks/usePullDown";
import { Elapsed } from "./Elapsed";

interface Props {
  distance: number;
  waking: boolean;
}

/** Bandeau du haut : suit le geste, puis compte les secondes d'attente. */
export function WakeIndicator({ distance, waking }: Props) {
  if (waking) {
    return (
      <div className="wake">
        <LoaderCircle className="spin" />
        <span role="status">J'interroge la voiture</span>
        <Elapsed />
      </div>
    );
  }
  if (distance === 0) return null;
  const ready = distance >= PULL_THRESHOLD;
  return (
    <div className="wake" style={{ height: distance }} aria-hidden="true">
      <ArrowDown className={ready ? "flip ready" : "flip"} />
      {ready ? "Relâche pour interroger la voiture" : "Tire encore"}
    </div>
  );
}
