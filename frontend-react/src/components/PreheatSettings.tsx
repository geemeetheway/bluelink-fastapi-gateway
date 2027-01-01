import type { Settings } from "../hooks/useSettings";
import type { VehicleConfig } from "../types";
import { Stepper } from "./Stepper";
import { StormSettings } from "./StormSettings";
import { Switch } from "./Switch";

interface Props {
  config: VehicleConfig;
  update: Settings["update"];
}

const DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"];
const degrees = new Intl.NumberFormat("fr-CA", { maximumFractionDigits: 1 });

export function PreheatSettings({ config, update }: Props) {
  const rule = config.preheat;
  const change = (changes: Partial<VehicleConfig["preheat"]>) =>
    update({ preheat: { ...rule, ...changes } });

  /** La condition de température a besoin de la météo : on l'active avec elle. */
  function setCold(cold: boolean) {
    update({
      weather_enabled: config.weather_enabled || cold,
      preheat: { ...rule, below_c: cold ? 0 : null },
    });
  }

  function setEnabled(enabled: boolean) {
    const below_c = config.weather_enabled ? rule.below_c : null;
    update({ preheat: { ...rule, enabled, below_c } });
  }

  return (
    <>
      <Switch label="Chauffer l'auto à l'horaire" checked={rule.enabled} onChange={setEnabled}>
        Une seule tentative par jour, dans les dix minutes suivant l'heure choisie.
      </Switch>
      {rule.enabled && (
        <>
          <label className="field">
            <span>Heure de départ du chauffage</span>
            <input
              type="time"
              value={rule.at.slice(0, 5)}
              onChange={(event) => event.target.value && change({ at: event.target.value })}
              required
            />
          </label>
          <div className="choices week" role="group" aria-label="Jours">
            {DAYS.map((day, index) => (
              <label key={day}>
                <input
                  type="checkbox"
                  aria-label={day}
                  checked={rule.days.includes(index)}
                  onChange={(event) =>
                    change({
                      days: event.target.checked
                        ? [...rule.days, index].sort()
                        : rule.days.filter((known) => known !== index),
                    })
                  }
                />
                <span>{day[0].toUpperCase()}</span>
              </label>
            ))}
          </div>
          <Stepper
            label="Température"
            value={rule.temperature}
            min={17}
            max={27}
            step={0.5}
            format={(value) => `${degrees.format(value)} °C`}
            onChange={(temperature) => change({ temperature })}
          />
          <Stepper
            label="Durée"
            value={rule.duration_minutes}
            min={5}
            max={30}
            step={5}
            format={(value) => `${value} min`}
            onChange={(duration_minutes) => change({ duration_minutes })}
          />
          <Switch
            label="Seulement par temps froid"
            checked={rule.below_c != null}
            onChange={setCold}
          >
            Utilise la météo : la position, arrondie à environ 10 km, est envoyée à Open-Meteo.
          </Switch>
          {rule.below_c != null && (
            <Stepper
              label="Sous"
              value={rule.below_c}
              min={-30}
              max={15}
              step={1}
              format={(value) => `${degrees.format(value)} °C`}
              onChange={(below_c) => change({ below_c })}
            />
          )}
          <Switch
            label="Seulement si elle est branchée"
            checked={rule.only_plugged}
            onChange={(only_plugged) => change({ only_plugged })}
          />
          <Switch
            label="Dégivrage"
            checked={rule.defrost}
            onChange={(defrost) => change({ defrost })}
          />
          <Switch
            label="Volant et miroirs chauffants"
            checked={rule.heated_wheel}
            onChange={(heated_wheel) => change({ heated_wheel })}
          />
          <StormSettings config={config} update={update} />
        </>
      )}
    </>
  );
}
