import { Check, Play, PlugZap, Square } from "lucide-react";
import { useState } from "react";
import { UNKNOWN } from "../format";
import type { CommandRunner } from "../hooks/useCommand";
import type { VehicleStatus } from "../types";
import { Panel } from "./Panel";
import { Stepper } from "./Stepper";

interface Props {
  status: VehicleStatus | null;
  command: CommandRunner;
}

function chargeLabel(status: VehicleStatus | null) {
  if (status?.is_charging) return "En cours";
  if (status?.is_plugged == null) return UNKNOWN;
  return status.is_plugged ? "En attente" : "Débranchée";
}

const percent = (value: number) => `${value} %`;

export function ChargePanel({ status, command }: Props) {
  // null = pas modifié : on affiche la limite actuelle de la voiture.
  const [ac, setAc] = useState<number | null>(null);
  const [dc, setDc] = useState<number | null>(null);
  const acLimit = ac ?? status?.charge_limit_ac ?? 80;
  const dcLimit = dc ?? status?.charge_limit_dc ?? 80;
  const changed =
    (ac !== null && ac !== status?.charge_limit_ac) ||
    (dc !== null && dc !== status?.charge_limit_dc);

  async function saveLimits() {
    const confirmed = await command.send("Limites de recharge", "charge/limits", {
      ac: acLimit,
      dc: dcLimit,
    });
    if (confirmed) {
      setAc(null);
      setDc(null);
    }
  }

  return (
    <Panel
      icon={PlugZap}
      title="Recharge"
      state={chargeLabel(status)}
      tone={status?.is_charging ? "active" : "neutral"}
    >
      <fieldset disabled={command.busy}>
        <legend className="sr-only">Commandes de la recharge</legend>
        <div className="pair">
          <button
            type="button"
            className={status?.is_plugged && !status.is_charging ? "primary" : undefined}
            onClick={() => void command.send("Recharge", "charge/start")}
          >
            <Play />
            Démarrer
          </button>
          <button
            type="button"
            className={status?.is_charging ? "primary" : undefined}
            onClick={() => void command.send("Arrêt de la recharge", "charge/stop")}
          >
            <Square />
            Arrêter
          </button>
        </div>
        <Stepper
          label="Limite lente"
          value={acLimit}
          min={50}
          max={100}
          step={10}
          format={percent}
          onChange={setAc}
        />
        <Stepper
          label="Limite rapide"
          value={dcLimit}
          min={50}
          max={100}
          step={10}
          format={percent}
          onChange={setDc}
        />
        {changed && (
          <button type="button" className="primary" onClick={() => void saveLimits()}>
            <Check />
            Enregistrer les limites
          </button>
        )}
      </fieldset>
    </Panel>
  );
}
