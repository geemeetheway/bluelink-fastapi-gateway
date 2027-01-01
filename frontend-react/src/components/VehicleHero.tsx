import { ArrowDown, Clock, Radio, RefreshCw } from "lucide-react";
import { fullDate, timeAgo, withUnit } from "../format";
import { useNow } from "../hooks/useNow";
import type { VehicleStatus } from "../types";
import { BatteryGauge } from "./BatteryGauge";
import { ChargeState } from "./ChargeState";

interface Props {
  status: VehicleStatus | null;
  loading: boolean;
  canRead: boolean;
  /** Lecture en cours, s'il y en a une */
  reading: "server" | "car" | null;
  onRefresh: (wakeCar: boolean) => void;
}

export function VehicleHero({ status, loading, canRead, reading, onRefresh }: Props) {
  const now = useNow(30_000);
  const disabled = !canRead || reading !== null;

  return (
    <section className="hero" aria-label="Batterie" aria-busy={loading || reading !== null}>
      <div className="hero-figures">
        <p className="level">{withUnit(status?.battery_level ?? null, "%")}</p>
        <p className="range">{withUnit(status?.total_range_km ?? null, "km")}</p>
        <ChargeState status={status} />
      </div>

      <BatteryGauge
        level={status?.battery_level ?? null}
        limit={status?.charge_limit_ac ?? null}
        charging={status?.is_charging === true}
      />

      <div className="freshness">
        <p>
          <Clock />
          {status ? (
            <time dateTime={status.timestamp} title={fullDate(status.timestamp)}>
              Reçu de la voiture {timeAgo(status.timestamp, now)}
            </time>
          ) : loading ? (
            "Chargement de l'état"
          ) : canRead ? (
            "Aucun état encore. Appuie sur Actualiser."
          ) : (
            "Connecte-toi à Hyundai pour lire l'état."
          )}
        </p>
        <div className="actions">
          <button type="button" disabled={disabled} onClick={() => onRefresh(false)}>
            <RefreshCw className={reading === "server" ? "spin" : undefined} />
            Actualiser
          </button>
          <button
            type="button"
            disabled={disabled}
            title="Plus lent, et sollicite la batterie 12 V"
            onClick={() => onRefresh(true)}
          >
            <Radio />
            Interroger la voiture
          </button>
        </div>
        {canRead && (
          <p className="touch-only">
            <ArrowDown />
            Ou tire la page vers le bas pour l'interroger.
          </p>
        )}
      </div>
    </section>
  );
}
