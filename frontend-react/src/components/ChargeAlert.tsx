import { Play, PlugZap } from "lucide-react";
import { useEffect, useState } from "react";
import { getChargeAlert } from "../api/insights";
import { hour } from "../format";
import type { CommandRunner } from "../hooks/useCommand";
import type { ChargeAlert as Alert, VehicleStatus } from "../types";

interface Props {
  vehicleId: number;
  /** L'alerte est relue à chaque nouvel état de la voiture. */
  status: VehicleStatus | null;
  command: CommandRunner;
}

/** Branchée, mais ne charge pas : quoi vérifier, et de quoi essayer tout de suite. */
export function ChargeAlert({ vehicleId, status, command }: Props) {
  const [alert, setAlert] = useState<Alert | null>(null);

  useEffect(() => {
    let cancelled = false;
    getChargeAlert(vehicleId).then(
      (loaded) => !cancelled && setAlert(loaded),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId, status]);

  if (!alert) return null;
  return (
    <section className="charge-alert" aria-labelledby="charge-alert">
      <h2 id="charge-alert">
        <PlugZap />
        Branchée, mais ne charge pas
      </h2>
      <p>
        Batterie à {alert.level} %.
        {alert.planned &&
          ` La recharge devait commencer à ${hour.format(new Date(alert.expected_at))}.`}
      </p>
      <p>À vérifier&nbsp;:</p>
      <ul>
        <li>la borne, allumée et sans voyant d'erreur</li>
        <li>le disjoncteur de la borne</li>
        <li>le câble, enfoncé jusqu'au fond</li>
        {!alert.schedule_known && <li>un horaire de recharge réglé dans l'auto</li>}
      </ul>
      <button
        type="button"
        className="primary"
        disabled={command.busy}
        onClick={() => void command.send("Recharge", "charge/start")}
      >
        <Play />
        Essayer de démarrer la recharge
      </button>
    </section>
  );
}
