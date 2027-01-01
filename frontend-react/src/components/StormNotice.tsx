import { CloudSnow, Undo2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { getStormPlan } from "../api/insights";
import { hour } from "../format";
import type { Settings } from "../hooks/useSettings";
import type { StormPlan } from "../types";

interface Props {
  vehicleId: number;
  settings: Settings;
}

/** Le préchauffage partira plus tôt : pourquoi, à quelle heure, et de quoi l'annuler. */
export function StormNotice({ vehicleId, settings }: Props) {
  const [plan, setPlan] = useState<StormPlan | null>(null);
  const { config, update } = settings;

  useEffect(() => {
    let cancelled = false;
    getStormPlan(vehicleId).then(
      (loaded) => !cancelled && setPlan(loaded),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId]);

  if (!plan || !config?.storm.enabled) return null;
  const kept = config.storm.cancelled_on === plan.day;
  const time = (iso: string) => hour.format(new Date(iso));
  return (
    <section className="heads-up" aria-labelledby="storm">
      <h2 id="storm">
        <CloudSnow />
        {title(plan)}
      </h2>
      <p>
        {kept
          ? `Le préchauffage garde son heure, ${time(plan.usual_at)}.`
          : `Le préchauffage partira à ${time(plan.starts_at)}, au lieu de ${time(plan.usual_at)}.`}{" "}
        Minimum prévu&nbsp;: {Math.round(plan.lowest).toString().replace("-", "−")} °C.
      </p>
      <button
        type="button"
        onClick={() =>
          update({ storm: { ...config.storm, cancelled_on: kept ? null : plan.day } })
        }
      >
        {kept ? <Undo2 /> : <X />}
        {kept ? "Partir plus tôt finalement" : "Annuler pour cette fois"}
      </button>
      {settings.error && <p role="alert">{settings.error}</p>}
    </section>
  );
}

function title({ snow_cm, ice }: StormPlan): string {
  const snow = snow_cm >= 1 ? `Environ ${Math.round(snow_cm)} cm de neige` : null;
  if (snow && ice) return `${snow} et du verglas`;
  return snow ?? (ice ? "Pluie verglaçante prévue" : "Un peu de neige prévue");
}
