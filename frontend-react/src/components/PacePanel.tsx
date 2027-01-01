import { Timer } from "lucide-react";
import { useEffect, useState } from "react";
import { getReadingPace } from "../api/insights";
import { until } from "../format";
import { useNow } from "../hooks/useNow";
import type { Settings } from "../hooks/useSettings";
import type { ReadingPace, VehicleConfig } from "../types";
import { Panel } from "./Panel";
import { Stepper } from "./Stepper";
import { Switch } from "./Switch";
import { TimeField } from "./TimeField";

interface Props {
  vehicleId: number;
  config: VehicleConfig;
  settings: Settings;
}

const DAY = 24 * 60;

/** À quelle fréquence demander à Hyundai ce qu'elle sait de la voiture. */
export function PacePanel({ vehicleId, config, settings }: Props) {
  const { status, update } = settings;
  const rule = config.pace;
  const [pace, setPace] = useState<ReadingPace | null>(null);
  const now = useNow(60_000);
  const change = (changes: Partial<VehicleConfig["pace"]>) =>
    update({ pace: { ...rule, ...changes } });

  // Relu après chaque enregistrement : le rythme en cours peut avoir changé.
  useEffect(() => {
    if (status === "saving") return;
    let cancelled = false;
    getReadingPace(vehicleId).then(
      (loaded) => !cancelled && setPace(loaded),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId, status, now]);

  if (!pace) return null;
  const usual = pace.usual_minutes;
  if (pace.state === "off") {
    return (
      <Panel icon={Timer} title="Lectures" state="Arrêtées" tone="warn">
        <p className="note">
          Aucune lecture automatique&nbsp;: <code>BLUELINK_SYNC_MINUTES</code> est à 0 dans ton
          fichier <code>.env</code>.
        </p>
      </Panel>
    );
  }

  const active = rule.awake || rule.away;
  return (
    <Panel
      icon={Timer}
      title="Lectures"
      state={`Aux ${pace.minutes} min`}
      tone={pace.state === "slowed" ? "warn" : pace.state === "fast" ? "active" : "neutral"}
    >
      <p className="note">
        L'application demande à Hyundai ce qu'elle sait de ta voiture, sans la réveiller.
        D'habitude, c'est toutes les {usual} minutes.
      </p>
      <Switch
        label="Plus souvent quand je ne dors pas"
        checked={rule.awake}
        onChange={(awake) => change({ awake })}
      />
      {rule.awake && (
        <>
          <TimeField
            label="Lever"
            value={rule.wake_at}
            onChange={(wake_at) => change({ wake_at })}
          />
          <TimeField
            label="Coucher"
            value={rule.sleep_at}
            onChange={(sleep_at) => change({ sleep_at })}
          />
        </>
      )}
      <Switch
        label="Plus souvent hors de la maison"
        checked={rule.away}
        onChange={(away) => change({ away })}
      />
      {rule.away && config.home_latitude === null && (
        <p className="flag-line">
          Il manque l'emplacement de ta maison&nbsp;: définis-le plus bas, sous Calculs.
        </p>
      )}
      {rule.awake && rule.away && (
        <div className="choices two" role="radiogroup" aria-label="Conditions">
          {[
            { both: true, label: "Les deux à la fois" },
            { both: false, label: "L'un ou l'autre" },
          ].map(({ both, label }) => (
            <label key={label}>
              <input
                type="radio"
                name="pace-both"
                checked={rule.both === both}
                onChange={() => change({ both })}
              />
              <span>{label}</span>
            </label>
          ))}
        </div>
      )}
      {active && (
        <>
          <Stepper
            label="Lire toutes les"
            value={rule.minutes}
            min={5}
            max={Math.max(5, usual - 5)}
            step={5}
            format={(value) => `${value} min`}
            onChange={(minutes) => change({ minutes })}
          />
          {pace.state === "slowed" && pace.slowed_until && (
            <p className="flag-line" role="status">
              Une lecture a échoué&nbsp;: retour aux {usual} minutes{" "}
              {until(pace.slowed_until, now)}.
            </p>
          )}
          <p className="note">
            Au plus {mostReads(rule, usual)} lectures par jour, contre{" "}
            {Math.round(DAY / usual)} d'habitude. Si Hyundai en refuse une, l'application
            ralentit d'elle-même.
          </p>
        </>
      )}
    </Panel>
  );
}

/** La pire journée : voiture partie tout le temps, si cette condition compte. */
function mostReads(rule: VehicleConfig["pace"], usual: number): number {
  const awake = (toMinutes(rule.sleep_at) - toMinutes(rule.wake_at) + DAY) % DAY;
  const fast = rule.awake && (rule.both || !rule.away) ? awake : DAY;
  return Math.round(fast / Math.min(rule.minutes, usual) + (DAY - fast) / usual);
}

function toMinutes(at: string): number {
  const [hours, minutes] = at.split(":").map(Number);
  return hours * 60 + minutes;
}
