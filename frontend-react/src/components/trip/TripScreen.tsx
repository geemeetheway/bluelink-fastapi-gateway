import { ArrowLeft } from "lucide-react";
import { useEffect, useState } from "react";
import { errorMessage } from "../../api/client";
import { getPlanner } from "../../api/planner";
import type { CommandRunner } from "../../hooks/useCommand";
import type { Settings } from "../../hooks/useSettings";
import type { PlannerState, VehicleStatus } from "../../types";
import { ErrorMessage } from "../ErrorMessage";
import { PlannerSetup } from "./PlannerSetup";
import { TripForm } from "./TripForm";

interface Props {
  vehicleId: number;
  status: VehicleStatus | null;
  settings: Settings;
  /** Nul si la voiture ne reçoit pas de commande */
  command: CommandRunner | null;
}

const POLL_MS = 3000;

/** Un long trajet, avec ses arrêts aux bornes. Rien n'est enregistré. */
export function TripScreen({ vehicleId, status, settings, command }: Props) {
  const [planner, setPlanner] = useState<PlannerState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const working = planner?.map.stage != null;

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      getPlanner().then(
        (found) => {
          if (cancelled) return;
          setPlanner(found);
          setError(null);
        },
        (cause) => !cancelled && setError(errorMessage(cause)),
      );
    if (!working) void load();
    const timer = working ? window.setInterval(() => void load(), POLL_MS) : undefined;
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [working]);

  const ready = planner?.map.built_at != null && planner.stations.configured;
  return (
    <div className="screen voyage">
      <a className="quiet back" href="#voiture">
        <ArrowLeft />
        La voiture
      </a>
      <h2>Planifier un voyage</h2>
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {settings.error && <ErrorMessage>{settings.error}</ErrorMessage>}
      {!planner && !error && <p className="muted">Chargement</p>}
      {planner && ready && settings.config && (
        <TripForm
          vehicleId={vehicleId}
          status={status}
          config={settings.config}
          update={settings.update}
          command={command}
          search={planner.search}
          saving={settings.status === "saving"}
          // Le premier voyage télécharge la liste des bornes.
          onPlanned={() => void getPlanner().then(setPlanner, () => undefined)}
        />
      )}
      {planner && <PlannerSetup planner={planner} ready={ready} onChange={setPlanner} />}
    </div>
  );
}
