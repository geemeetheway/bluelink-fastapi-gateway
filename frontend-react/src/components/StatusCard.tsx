import type { VehicleStatus } from "../types";

interface Props {
  status: VehicleStatus | null;
  canRead: boolean;
  /** Lecture en cours, s'il y en a une */
  reading: "server" | "car" | null;
  onRefresh: (wakeCar: boolean) => void;
}

const UNKNOWN = "—";
const number = new Intl.NumberFormat("fr-CA", { maximumFractionDigits: 0 });
const dateTime = new Intl.DateTimeFormat("fr-CA", { dateStyle: "long", timeStyle: "short" });

const withUnit = (value: number | null, unit: string) =>
  value == null ? UNKNOWN : `${number.format(value)} ${unit}`;

const either = (value: boolean | null, yes: string, no: string) =>
  value == null ? UNKNOWN : value ? yes : no;

function duration(minutes: number | null) {
  if (minutes == null) return UNKNOWN;
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours} h ${String(minutes % 60).padStart(2, "0")}` : `${minutes} min`;
}

function chargeState(status: VehicleStatus) {
  if (status.is_charging) return "En recharge";
  return either(status.is_plugged, "Branchée, en attente", "Débranchée");
}

export function StatusCard({ status, canRead, reading, onRefresh }: Props) {
  const disabled = !canRead || reading !== null;

  return (
    <section className="card">
      <div className="row spread">
        <h2>État</h2>
        <div className="row">
          <button type="button" disabled={disabled} onClick={() => onRefresh(false)}>
            {reading === "server" ? "Lecture…" : "Actualiser"}
          </button>
          <button
            type="button"
            disabled={disabled}
            title="Plus lent, et sollicite la batterie 12 V"
            onClick={() => onRefresh(true)}
          >
            {reading === "car" ? "La voiture répond…" : "Interroger la voiture"}
          </button>
        </div>
      </div>

      {canRead && (
        <p className="muted touch-only">
          Tire la page vers le bas pour obtenir l'état actuel de la voiture.
        </p>
      )}

      {!status && <p className="muted">Aucun état enregistré pour l'instant.</p>}

      {status && (
        <>
          <p className="muted">
            Transmis par la voiture le {dateTime.format(new Date(status.timestamp))}
          </p>
          <div className="battery">
            <strong>{withUnit(status.battery_level, "%")}</strong>
            <span>{withUnit(status.total_range_km, "km")} d'autonomie</span>
            {status.battery_level != null && (
              <meter min={0} max={100} value={status.battery_level} aria-label="Batterie" />
            )}
          </div>
          <dl>
            <Item
              label="Portes"
              value={either(status.doors_locked, "Verrouillées", "Déverrouillées")}
              warn={status.doors_locked === false}
            />
            <Item label="Climatisation" value={either(status.climate_on, "En marche", "Arrêtée")} />
            <Item label="Recharge" value={chargeState(status)} />
            {status.is_charging && (
              <Item label="Temps restant" value={duration(status.remaining_charge_minutes)} />
            )}
            <Item label="Limite, recharge lente" value={withUnit(status.charge_limit_ac, "%")} />
            <Item label="Limite, recharge rapide" value={withUnit(status.charge_limit_dc, "%")} />
            <Item label="Odomètre" value={withUnit(status.odometer_km, "km")} />
            <Item label="Batterie 12 V" value={withUnit(status.battery_12v_level, "%")} />
          </dl>
          {status.latitude != null && status.longitude != null && (
            <a
              href={`https://www.google.com/maps?q=${status.latitude},${status.longitude}`}
              target="_blank"
              rel="noreferrer"
            >
              Voir la position sur Google Maps
            </a>
          )}
        </>
      )}
    </section>
  );
}

function Item({ label, value, warn = false }: { label: string; value: string; warn?: boolean }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd className={warn ? "warn" : undefined}>{value}</dd>
    </div>
  );
}
