import { ChevronRight, type LucideIcon, ShieldAlert, Wrench } from "lucide-react";
import { useEffect, useState } from "react";
import { getMaintenance, getRecalls } from "../api/insights";
import type { MaintenanceOverview, RecallOverview } from "../types";

/** Sur l'écran de la voiture, tant qu'il reste quelque chose à faire. */
export function Notices({ vehicleId }: { vehicleId: number }) {
  const recalls = useLoaded(getRecalls, vehicleId);
  const maintenance = useLoaded(getMaintenance, vehicleId);
  return (
    <>
      <Notice
        icon={ShieldAlert}
        href="#historique/rappels"
        text={recalls && recallText(recalls)}
      />
      <Notice
        icon={Wrench}
        href="#historique/entretien"
        text={maintenance && maintenanceText(maintenance)}
      />
    </>
  );
}

/** En cas d'échec, rien ici : l'écran concerné donne l'explication. */
function useLoaded<T>(load: (id: number) => Promise<T>, vehicleId: number): T | null {
  const [data, setData] = useState<T | null>(null);
  useEffect(() => {
    let cancelled = false;
    load(vehicleId).then(
      (loaded) => !cancelled && setData(loaded),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [load, vehicleId]);
  return data;
}

function Notice(props: { icon: LucideIcon; href: string; text: string | null }) {
  const { icon: Icon, href, text } = props;
  if (!text) return null;
  return (
    <a className="notice" href={href}>
      <Icon />
      <span>{text}</span>
      <ChevronRight />
    </a>
  );
}

function recallText({ recalls, vin_check }: RecallOverview): string | null {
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

/** Une seule ligne : le plus pressant d'abord. */
function maintenanceText({ items, tire_change }: MaintenanceOverview): string | null {
  const season = tire_change?.to === "winter" ? "d'hiver" : "d'été";
  if (tire_change?.state === "late") return `Pneus ${season} à poser`;
  for (const [state, label] of [
    ["late", "à faire"],
    ["soon", "à prévoir"],
  ]) {
    if (state === "soon" && tire_change) return `Pneus ${season} à prévoir`;
    const found = items.filter((item) => item.state === state);
    if (found.length === 1) return `${found[0].name} : ${label}`;
    if (found.length) return `${found.length} entretiens ${label}`;
  }
  return null;
}
