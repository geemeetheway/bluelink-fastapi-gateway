import { House, MapPin, PlugZap } from "lucide-react";
import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { getCharges, getConsumption } from "../api/insights";
import type {
  ChargeHistory,
  ChargeSession,
  ConsumptionHistory,
  VehicleConfig,
} from "../types";
import { ErrorMessage } from "./ErrorMessage";
import { TemperatureChart } from "./TemperatureChart";

interface Props {
  vehicleId: number;
  config: VehicleConfig | null;
}

const PERIODS = [
  { days: 30, label: "30 jours" },
  { days: 90, label: "90 jours" },
  { days: 365, label: "1 an" },
];
const FIRST_SESSIONS = 5;

const money = new Intl.NumberFormat("fr-CA", { style: "currency", currency: "CAD" });
const whole = new Intl.NumberFormat("fr-CA", { maximumFractionDigits: 0 });
const oneDecimal = new Intl.NumberFormat("fr-CA", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const monthName = new Intl.DateTimeFormat("fr-CA", { month: "long", year: "numeric" });
const shortDay = new Intl.DateTimeFormat("fr-CA", { day: "numeric", month: "short" });

interface Data {
  charges: ChargeHistory;
  consumption: ConsumptionHistory;
}

export function HistoryScreen({ vehicleId, config }: Props) {
  const [days, setDays] = useState(90);
  const [data, setData] = useState<Data | null>(null);
  const [loadedDays, setLoadedDays] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getCharges(vehicleId, days), getConsumption(vehicleId, days)])
      .then(([charges, consumption]) => {
        if (cancelled) return;
        setData({ charges, consumption });
        setLoadedDays(days);
        setError(null);
      })
      .catch((cause) => !cancelled && setError(errorMessage(cause)));
    return () => {
      cancelled = true;
    };
  }, [vehicleId, days]);

  return (
    <div className="screen">
      <div className="choices" role="radiogroup" aria-label="Période">
        {PERIODS.map((period) => (
          <label key={period.days}>
            <input
              type="radio"
              name="period"
              checked={days === period.days}
              onChange={() => setDays(period.days)}
            />
            <span>{period.label}</span>
          </label>
        ))}
      </div>
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {data && (
        <div className="history" data-stale={loadedDays !== days}>
          <Charges charges={data.charges} homeKnown={config?.home_latitude != null} />
          <Consumption
            consumption={data.consumption}
            weatherEnabled={config?.weather_enabled === true}
          />
        </div>
      )}
    </div>
  );
}

function Charges({ charges, homeKnown }: { charges: ChargeHistory; homeKnown: boolean }) {
  const [showAll, setShowAll] = useState(false);
  const { months, sessions } = charges;
  const cost = months.reduce((sum, month) => sum + month.cost, 0);
  const energy = months.reduce((sum, month) => sum + month.energy_kwh, 0);
  const visible = showAll ? sessions : sessions.slice(0, FIRST_SESSIONS);

  return (
    <section>
      <h2>Recharge</h2>
      {sessions.length === 0 ? (
        <p className="muted">
          Aucune recharge sur cette période. L'historique se remplit à partir du premier
          relevé.
        </p>
      ) : (
        <>
          <p className="headline">
            <strong>{money.format(cost)}</strong>
            <span>
              {whole.format(energy)} kWh en {sessions.length} recharge
              {sessions.length > 1 && "s"}
            </span>
          </p>
          <table>
            <caption className="sr-only">Recharge par mois</caption>
            <thead>
              <tr>
                <th scope="col">Mois</th>
                <th scope="col">Énergie</th>
                <th scope="col">Coût</th>
              </tr>
            </thead>
            <tbody>
              {months.map((month) => (
                <tr key={month.month}>
                  <th scope="row">{monthName.format(new Date(`${month.month}-15T12:00`))}</th>
                  <td>{whole.format(month.energy_kwh)} kWh</td>
                  <td>{money.format(month.cost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h3>Dernières recharges</h3>
          <ul className="sessions">
            {visible.map((session) => (
              <SessionRow key={session.ended_at} session={session} />
            ))}
          </ul>
          {sessions.length > FIRST_SESSIONS && (
            <button type="button" onClick={() => setShowAll(!showAll)}>
              {showAll ? "Voir moins" : `Voir les ${sessions.length} recharges`}
            </button>
          )}
          <p className="note">
            Estimé d'après la hausse du niveau, avec 10 % de pertes.{" "}
            {homeKnown
              ? "Les bornes publiques ne sont pas comptées dans le coût."
              : "Définis ta maison dans Automatisations pour séparer les bornes publiques."}
          </p>
        </>
      )}
    </section>
  );
}

function SessionRow({ session }: { session: ChargeSession }) {
  const isPublic = session.at_home === false;
  return (
    <li>
      {session.at_home == null ? (
        <PlugZap aria-label="Lieu inconnu" />
      ) : isPublic ? (
        <MapPin aria-label="Borne publique" />
      ) : (
        <House aria-label="Maison" />
      )}
      <span>{shortDay.format(new Date(session.ended_at))}</span>
      <span className="muted">
        {session.from_level} à {session.to_level} %
      </span>
      <span>{oneDecimal.format(session.energy_kwh)} kWh</span>
      <span>{session.cost == null ? "Publique" : money.format(session.cost)}</span>
    </li>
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
