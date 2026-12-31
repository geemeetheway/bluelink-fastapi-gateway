import { getConsumption } from "../../api/insights";
import { oneDecimal, whole } from "../../format";
import type { ConsumptionHistory } from "../../types";
import { TemperatureChart } from "../TemperatureChart";
import { Loaded } from "./Loaded";

interface Props {
  vehicleId: number;
  days: number;
  weatherEnabled: boolean;
}

export function ConsumptionSection({ vehicleId, days, weatherEnabled }: Props) {
  return (
    <Loaded load={getConsumption} vehicleId={vehicleId} days={days}>
      {(consumption) => (
        <Consumption consumption={consumption} weatherEnabled={weatherEnabled} />
      )}
    </Loaded>
  );
}

function Consumption(props: { consumption: ConsumptionHistory; weatherEnabled: boolean }) {
  const { per_100_km, distance_km, bands } = props.consumption;

  return (
    <section>
      <h2>Consommation</h2>
      {per_100_km == null ? (
        <p className="muted">Aucun trajet de plus de 5 km sur cette période.</p>
      ) : (
        <>
          <p className="headline">
            <strong>{oneDecimal.format(per_100_km)}</strong>
            <span>kWh aux 100 km, sur {whole.format(distance_km)} km</span>
          </p>
          <h3>Selon la température dehors</h3>
          {bands.length > 0 ? (
            <TemperatureChart bands={bands} />
          ) : (
            <p className="muted">
              {props.weatherEnabled
                ? "La température des journées passées sera ajoutée à la prochaine lecture."
                : "Active la météo dans Automatisations pour voir l'effet du froid."}
            </p>
          )}
        </>
      )}
    </section>
  );
}
