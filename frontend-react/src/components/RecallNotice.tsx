import { ChevronRight, ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { getRecalls } from "../api/insights";
import type { RecallOverview } from "../types";

/** Rappel sur l'écran de la voiture tant qu'il reste quelque chose à faire. */
export function RecallNotice({ vehicleId }: { vehicleId: number }) {
  const [data, setData] = useState<RecallOverview | null>(null);

  useEffect(() => {
    let cancelled = false;
    // En cas d'échec, l'écran Rappels donne l'explication.
    getRecalls(vehicleId).then(
      (loaded) => !cancelled && setData(loaded),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId]);

  const text = data && reminder(data);
  if (!text) return null;
  return (
    <a className="notice" href="#historique/rappels">
      <ShieldAlert />
      <span>{text}</span>
      <ChevronRight />
    </a>
  );
}

function reminder({ recalls, vin_check }: RecallOverview): string | null {
  const active = recalls.filter((recall) => !recall.replaced_by);
  const todo = active.filter((recall) => recall.answer === "to_repair");
  if (todo.length) {
    return `Réparation à faire : rappel ${todo.map((recall) => recall.number).join(", ")}`;
  }
  const open = active.filter((recall) => !recall.answer).length;
  if (open) {
    return open > 1
      ? `${open} rappels visent ton modèle. Vérifie si ta voiture est touchée.`
      : "Un rappel vise ton modèle. Vérifie si ta voiture est touchée.";
  }
  if (vin_check === "never") return "Vérifie ton numéro de série dans l'outil de Hyundai.";
  if (vin_check === "due") return "Six mois ont passé : vérifie encore ton numéro de série.";
  return null;
}
