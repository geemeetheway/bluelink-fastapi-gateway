import type { Settings } from "../hooks/useSettings";
import type { VehicleConfig } from "../types";
import { Stepper } from "./Stepper";
import { Switch } from "./Switch";

interface Props {
  config: VehicleConfig;
  update: Settings["update"];
}

const COLD_NIGHT = -15;
const WHEN = [
  { when: "level", label: "Batterie basse" },
  { when: "tomorrow", label: "Pas assez pour demain" },
] as const;

export function PlugReminderSettings({ config, update }: Props) {
  const rule = config.plug_reminder;
  const tomorrow = rule.when === "tomorrow";
  const change = (changes: Partial<VehicleConfig["plug_reminder"]>) =>
    update({ plug_reminder: { ...rule, ...changes } });

  /** La prévision a besoin de la météo : on l'active avec elle. */
  function setCold(cold: boolean) {
    update({
      weather_enabled: config.weather_enabled || cold,
      plug_reminder: { ...rule, below_c: cold ? COLD_NIGHT : null },
    });
  }

  return (
    <>
      <Switch
        label="Branche ton auto"
        checked={rule.enabled}
        onChange={(enabled) =>
          change({ enabled, below_c: config.weather_enabled ? rule.below_c : null })
        }
      >
        Un rappel le soir, si elle est à la maison et débranchée. Ne la réveille pas.
      </Switch>
      {rule.enabled && (
        <>
          {config.home_latitude === null && (
            <p className="flag-line">
              Il manque l'emplacement de ta maison&nbsp;: définis-le plus bas, sous Calculs.
              D'ici là, ce rappel reste muet.
            </p>
          )}
          <label className="field">
            <span>Heure du rappel</span>
            <input
              type="time"
              value={rule.at.slice(0, 5)}
              onChange={(event) => event.target.value && change({ at: event.target.value })}
              required
            />
          </label>
          <div className="choices two" role="radiogroup" aria-label="Quand me le rappeler">
            <span className="stepper-label">Quand</span>
            {WHEN.map(({ when, label }) => (
              <label key={when}>
                <input
                  type="radio"
                  name="plug-when"
                  checked={rule.when === when}
                  onChange={() => change({ when })}
                />
                <span>{label}</span>
              </label>
            ))}
          </div>
          {tomorrow && (
            <>
              <p className="note">
                Selon ta distance habituelle ce jour-là, la température prévue et ta réserve.{" "}
                <a href="#voiture/demain">Voir la réponse pour demain</a>. Si c'est impossible
                à prévoir, le niveau ci-dessous décide.
              </p>
              <Switch
                label="Me le dire aussi quand ça suffit"
                checked={rule.also_fine}
                onChange={(also_fine) => change({ also_fine })}
              />
            </>
          )}
          <Stepper
            label="Batterie sous"
            value={rule.threshold}
            min={10}
            max={100}
            step={5}
            format={(value) => `${value} %`}
            onChange={(threshold) => change({ threshold })}
          />
          {!tomorrow && (
            <Switch
              label="Seulement avant une nuit froide"
              checked={rule.below_c !== null}
              onChange={setCold}
            >
              Utilise la météo : la position, arrondie à environ 10 km, est envoyée à
              Open-Meteo.
            </Switch>
          )}
          {!tomorrow && rule.below_c !== null && (
            <Stepper
              label="Nuit sous"
              value={rule.below_c}
              min={-35}
              max={5}
              step={5}
              format={(value) => `${value} °C`.replace("-", "−")}
              onChange={(below_c) => change({ below_c })}
            />
          )}
        </>
      )}
    </>
  );
}
