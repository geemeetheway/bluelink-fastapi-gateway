import type { Settings } from "../hooks/useSettings";
import type { VehicleConfig } from "../types";
import { Switch } from "./Switch";

interface Props {
  config: VehicleConfig;
  update: Settings["update"];
}

type Rule = VehicleConfig["off_peak"];

const TIMES: { name: "start" | "end" | "departure"; label: string; hint?: string }[] = [
  { name: "start", label: "Début de la nuit" },
  { name: "end", label: "Fin de la nuit" },
  { name: "departure", label: "Départ", hint: "Prête à cette heure-là" },
];

export function NightChargeSettings({ config, update }: Props) {
  const rule = config.off_peak;
  const change = (changes: Partial<Rule>) => update({ off_peak: { ...rule, ...changes } });

  return (
    <>
      <Switch
        label="Attendre les heures de nuit"
        checked={rule.enabled}
        onChange={(enabled) => change({ enabled })}
      >
        L'horaire est gardé dans la voiture : elle recharge même si ton serveur est éteint. Il
        remplace celui réglé dans l'auto.
      </Switch>
      {rule.enabled && (
        <>
          {TIMES.map(({ name, label, hint }) => (
            <label key={name} className="field">
              <span>
                {label}
                {hint && <small>{hint}</small>}
              </span>
              <input
                type="time"
                value={rule[name].slice(0, 5)}
                onChange={({ target }) => {
                  const other = { start: rule.end, end: rule.start, departure: "" }[name];
                  if (target.value && target.value !== other.slice(0, 5)) {
                    change({ [name]: target.value });
                  }
                }}
                required
              />
            </label>
          ))}
          <label className="field">
            <span>
              Puissance de la borne
              <small>En kilowatts</small>
            </span>
            <input
              type="number"
              inputMode="decimal"
              min={1}
              max={20}
              step={0.1}
              defaultValue={rule.charger_kw}
              onChange={({ target }) => {
                const power = target.valueAsNumber;
                if (power >= 1 && power <= 20) change({ charger_kw: power });
              }}
            />
          </label>
          <p className="note">
            Si la nuit ne suffit pas pour finir avant le départ, la recharge commence plus tôt
            ou finit plus tard.
          </p>
        </>
      )}
      <p className="note">
        Utile seulement si ton tarif change selon l'heure. Au tarif D ordinaire d'Hydro-Québec,
        le prix est le même jour et nuit.
      </p>
    </>
  );
}
