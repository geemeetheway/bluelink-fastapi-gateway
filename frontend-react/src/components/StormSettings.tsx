import type { Settings } from "../hooks/useSettings";
import type { VehicleConfig } from "../types";
import { Stepper } from "./Stepper";
import { Switch } from "./Switch";

interface Props {
  config: VehicleConfig;
  update: Settings["update"];
}

export function StormSettings({ config, update }: Props) {
  const rule = config.storm;
  const change = (changes: Partial<VehicleConfig["storm"]>) =>
    update({ storm: { ...rule, ...changes } });

  return (
    <>
      <Switch
        label="Mode tempête"
        checked={rule.enabled}
        onChange={(enabled) =>
          update({
            weather_enabled: config.weather_enabled || enabled,
            storm: { ...rule, enabled },
          })
        }
      >
        Part plus tôt, avec dégivrage, si la nuit apporte de la neige ou du verglas. Envoie la
        position, arrondie à environ 10 km, à Open-Meteo.
      </Switch>
      {rule.enabled && (
        <>
          <Stepper
            label="Neige, dès"
            value={rule.snow_cm}
            min={1}
            max={20}
            step={1}
            format={(value) => `${value} cm`}
            onChange={(snow_cm) => change({ snow_cm })}
          />
          <Stepper
            label="Partir plus tôt de"
            value={rule.advance_minutes}
            min={10}
            max={30}
            step={10}
            format={(value) => `${value} min`}
            onChange={(advance_minutes) => change({ advance_minutes })}
          />
          <Stepper
            label="Garder au moins"
            value={rule.min_level}
            min={10}
            max={80}
            step={5}
            format={(value) => `${value} %`}
            onChange={(min_level) => change({ min_level })}
          />
          <Switch
            label="J'ai un garage à la maison"
            checked={rule.garage_at_home}
            onChange={(garage_at_home) => change({ garage_at_home })}
          >
            Chez toi, rien ne change. Ailleurs, le mode reste actif.
          </Switch>
          {rule.garage_at_home && config.home_latitude === null && (
            <p className="flag-line">
              Il manque l'emplacement de ta maison&nbsp;: définis-le plus bas, sous Calculs.
            </p>
          )}
          <p className="note">
            Le minimum de batterie vaut quand l'auto est débranchée. Le dégivrage fait fondre
            une mince couche&nbsp;: garde ton balai.
          </p>
        </>
      )}
    </>
  );
}
