import { Fan, Play, Snowflake, Square, Thermometer } from "lucide-react";
import { useState } from "react";
import { UNKNOWN } from "../format";
import type { CommandRunner } from "../hooks/useCommand";
import { Panel } from "./Panel";
import { Stepper } from "./Stepper";

interface Props {
  on: boolean | null;
  command: CommandRunner;
}

const DURATIONS = [5, 10, 20, 30];
const temperatureFormat = new Intl.NumberFormat("fr-CA", { minimumFractionDigits: 1 });

export function ClimatePanel({ on, command }: Props) {
  const [temperature, setTemperature] = useState(21);
  const [minutes, setMinutes] = useState(10);
  const [defrost, setDefrost] = useState(false);
  const [heatedWheel, setHeatedWheel] = useState(false);

  return (
    <Panel
      icon={Fan}
      title="Climatisation"
      state={on == null ? UNKNOWN : on ? "En marche" : "Arrêtée"}
      tone={on ? "active" : "neutral"}
    >
      <fieldset disabled={command.busy}>
        <legend className="sr-only">Commandes de la climatisation</legend>
        <Stepper
          label="Température"
          value={temperature}
          min={17}
          max={27}
          step={0.5}
          format={(value) => `${temperatureFormat.format(value)} °C`}
          onChange={setTemperature}
        />
        <div className="choices" role="radiogroup" aria-label="Durée">
          <span className="stepper-label">Durée</span>
          {DURATIONS.map((value) => (
            <label key={value}>
              <input
                type="radio"
                name="climate-duration"
                checked={minutes === value}
                onChange={() => setMinutes(value)}
              />
              <span>{value} min</span>
            </label>
          ))}
        </div>
        <div className="toggles">
          <label>
            <input
              type="checkbox"
              checked={defrost}
              onChange={(event) => setDefrost(event.target.checked)}
            />
            <span>
              <Snowflake />
              Dégivrage
            </span>
          </label>
          <label>
            <input
              type="checkbox"
              checked={heatedWheel}
              onChange={(event) => setHeatedWheel(event.target.checked)}
            />
            <span>
              <Thermometer />
              Volant et miroirs chauffants
            </span>
          </label>
        </div>
        <div className="pair">
          <button
            type="button"
            className={on ? undefined : "primary"}
            onClick={() =>
              void command.send("Climatisation", "climate/start", {
                temperature,
                duration_minutes: minutes,
                defrost,
                heated_wheel: heatedWheel,
              })
            }
          >
            <Play />
            Démarrer
          </button>
          <button
            type="button"
            className={on ? "primary" : undefined}
            onClick={() => void command.send("Arrêt de la climatisation", "climate/stop")}
          >
            <Square />
            Arrêter
          </button>
        </div>
      </fieldset>
    </Panel>
  );
}
