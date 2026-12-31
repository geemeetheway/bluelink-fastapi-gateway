import { useCallback, useState } from "react";
import { ErrorMessage } from "../components/ErrorMessage";
import { money, oneDecimal, whole } from "../format";
import { getCarDays, getVehicles } from "./api";
import { DailyChart, type Point } from "../components/DailyChart";
import { PeriodPicker } from "./PeriodPicker";
import type { AdminVehicle, CarDay } from "./types";
import { useLoaded } from "./useLoaded";

const PERIODS = [
  { days: 30, label: "30 jours" },
  { days: 90, label: "90 jours" },
  { days: 365, label: "1 an" },
];
/** Au-delà, une barre par jour devient trop mince pour être lue. */
const MAX_DAILY = 100;

export function CarScreen({ onRefused }: { onRefused: () => void }) {
  const { data: vehicles, error } = useLoaded(getVehicles, onRefused);
  const [chosen, setChosen] = useState<number | null>(null);
  const vehicle = vehicles?.find(({ id }) => id === chosen) ?? mostUsed(vehicles);

  if (error) return <ErrorMessage>{error}</ErrorMessage>;
  if (!vehicles) return <p className="muted">Chargement</p>;
  if (!vehicle) return <p className="muted">Aucun véhicule pour l'instant.</p>;
  return (
    <>
      {vehicles.length > 1 && (
        <select
          className="vehicle-select"
          aria-label="Véhicule"
          value={vehicle.id}
          onChange={(event) => setChosen(Number(event.target.value))}
        >
          {vehicles.map((item) => (
            <option key={item.id} value={item.id}>
              {item.nickname || `Véhicule ${item.id}`}
            </option>
          ))}
        </select>
      )}
      <Dashboard key={vehicle.id} vehicleId={vehicle.id} onRefused={onRefused} />
    </>
  );
}

function mostUsed(vehicles: AdminVehicle[] | null): AdminVehicle | undefined {
  return [...(vehicles ?? [])].sort((a, b) => b.readings - a.readings)[0];
}

function Dashboard({ vehicleId, onRefused }: { vehicleId: number; onRefused: () => void }) {
  const [days, setDays] = useState(90);
  const load = useCallback(() => getCarDays(vehicleId, days), [vehicleId, days]);
  const { data, error, stale } = useLoaded(load, onRefused);

  return (
    <>
      <PeriodPicker periods={PERIODS} days={days} onChange={setDays} />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {data && (
        <div className="dashboard" data-stale={stale}>
          <Charts days={data} />
          <p className="note">
            Recharge et coût estimés, sans le prix des bornes publiques. Batterie 12 V : niveau
            le plus bas du jour.
          </p>
        </div>
      )}
    </>
  );
}

function Charts({ days }: { days: CarDay[] }) {
  const weekly = days.length > MAX_DAILY;
  const groups = weekly ? chunk(days, 7) : days.map((day) => [day]);
  const points = (value: (group: CarDay[]) => number | null): Point[] =>
    groups.map((group) => ({ day: group[0].day, value: value(group) }));
  const sum = (items: CarDay[], field: "charged_kwh" | "cost" | "distance_km") =>
    items.reduce((total, day) => total + day[field], 0);

  const consumption = (group: CarDay[]) => {
    const known = group.filter((day) => day.per_100_km != null);
    const distance = sum(known, "distance_km");
    if (!distance) return null;
    const energy = known.reduce((all, day) => all + day.per_100_km! * day.distance_km, 0);
    return energy / distance;
  };
  const lowest = (group: CarDay[]) => {
    const known = group.map((day) => day.battery_12v).filter((level) => level != null);
    return known.length ? Math.min(...known) : null;
  };
  const average = consumption(days);
  const minimum = lowest(days);

  return (
    <div className="charts">
      <DailyChart
        title="Recharge"
        total={`${whole.format(sum(days, "charged_kwh"))} kWh`}
        kind="bar"
        weekly={weekly}
        points={points((group) => sum(group, "charged_kwh"))}
        format={(value) => `${oneDecimal.format(value)} kWh`}
      />
      <DailyChart
        title="Coût"
        total={money.format(sum(days, "cost"))}
        kind="bar"
        weekly={weekly}
        points={points((group) => sum(group, "cost"))}
        format={(value) => money.format(value)}
      />
      <DailyChart
        title="Consommation"
        total={average == null ? "—" : `${oneDecimal.format(average)} kWh aux 100 km`}
        kind="line"
        weekly={weekly}
        points={points(consumption)}
        format={(value) => `${oneDecimal.format(value)} kWh aux 100 km`}
      />
      <DailyChart
        title="Batterie 12 V"
        total={minimum == null ? "—" : `${minimum} % au plus bas`}
        kind="line"
        weekly={weekly}
        domain={[0, 100]}
        points={points(lowest)}
        format={(value) => `${whole.format(value)} %`}
      />
    </div>
  );
}

function chunk<T>(items: T[], size: number): T[][] {
  const groups = [];
  for (let start = 0; start < items.length; start += size) {
    groups.push(items.slice(start, start + size));
  }
  return groups;
}
