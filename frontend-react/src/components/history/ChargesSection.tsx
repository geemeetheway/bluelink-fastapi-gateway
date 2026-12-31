import { House, MapPin, PlugZap } from "lucide-react";
import { useState } from "react";
import { getCharges } from "../../api/insights";
import { money, monthName, oneDecimal, shortDay, whole } from "../../format";
import type { ChargeHistory, ChargeSession } from "../../types";
import { Loaded } from "./Loaded";

const FIRST_SESSIONS = 5;

interface Props {
  vehicleId: number;
  days: number;
  homeKnown: boolean;
}

export function ChargesSection({ vehicleId, days, homeKnown }: Props) {
  return (
    <Loaded load={getCharges} vehicleId={vehicleId} days={days}>
      {(charges) => <Charges charges={charges} homeKnown={homeKnown} />}
    </Loaded>
  );
}

function Charges({ charges, homeKnown }: { charges: ChargeHistory; homeKnown: boolean }) {
  const [showAll, setShowAll] = useState(false);
  const { months, sessions } = charges;
  const cost = sessions.reduce((sum, session) => sum + (session.cost ?? 0), 0);
  const energy = sessions.reduce((sum, session) => sum + session.energy_kwh, 0);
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
                  <th scope="row">{monthName(month.month)}</th>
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
