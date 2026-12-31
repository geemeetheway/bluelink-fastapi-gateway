import type { ConsumptionHistory } from "../types";

const oneDecimal = new Intl.NumberFormat("fr-CA", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const whole = new Intl.NumberFormat("fr-CA", { maximumFractionDigits: 0 });

/** Barres horizontales à partir de zéro. Chaque valeur est écrite : pas d'axe à lire. */
export function TemperatureChart({ bands }: { bands: ConsumptionHistory["bands"] }) {
  const longest = Math.max(...bands.map((band) => band.per_100_km));

  return (
    <ul className="bars" aria-label="Consommation en kWh aux 100 km, selon la température">
      {bands.map((band) => (
        <li key={band.label}>
          <span>{band.label}</span>
          <span className="track">
            <span className="bar" style={{ width: `${(band.per_100_km / longest) * 100}%` }} />
          </span>
          <strong>{oneDecimal.format(band.per_100_km)}</strong>
          <small>
            {band.days} jour{band.days > 1 && "s"}, {whole.format(band.distance_km)} km
          </small>
        </li>
      ))}
    </ul>
  );
}
