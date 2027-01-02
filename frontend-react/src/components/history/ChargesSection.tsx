import { FileUp, House, MapPin, Plus, PlugZap } from "lucide-react";
import { useState } from "react";
import { getCharges } from "../../api/insights";
import { fullDate, money, monthName, oneDecimal, shortDay, whole } from "../../format";
import type { ChargeHistory, ChargeSession, PublicCharge } from "../../types";
import { ChargeForm } from "./ChargeForm";
import { ChargeImport } from "./ChargeImport";
import { Loaded } from "./Loaded";

const FIRST_SESSIONS = 5;

interface Props {
  vehicleId: number;
  days: number;
  homeKnown: boolean;
}

export function ChargesSection({ vehicleId, days, homeKnown }: Props) {
  const [version, setVersion] = useState(0);
  return (
    <Loaded load={getCharges} vehicleId={vehicleId} days={days} version={version}>
      {(charges) => (
        <Charges
          vehicleId={vehicleId}
          days={days}
          charges={charges}
          homeKnown={homeKnown}
          onChanged={() => setVersion((current) => current + 1)}
        />
      )}
    </Loaded>
  );
}

interface ChargesProps {
  vehicleId: number;
  days: number;
  charges: ChargeHistory;
  homeKnown: boolean;
  onChanged: () => void;
}

function Charges({ vehicleId, days, charges, homeKnown, onChanged }: ChargesProps) {
  const [showAll, setShowAll] = useState(false);
  const [adding, setAdding] = useState<"form" | "file" | null>(null);
  const { months, sessions } = charges;
  const cost = sessions.reduce((sum, session) => sum + (session.cost ?? 0), 0);
  const energy = sessions.reduce((sum, session) => sum + session.energy_kwh, 0);
  const unknown = sessions.filter((session) => session.cost === null).length;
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
          {unknown > 0 && (
            <p className="note">
              Sans compter {unknown} recharge{unknown > 1 && "s"} publique{unknown > 1 && "s"}{" "}
              à coût inconnu.
            </p>
          )}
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
              <SessionRow
                key={session.ended_at + (session.charges[0]?.id ?? "")}
                vehicleId={vehicleId}
                session={session}
                onChanged={onChanged}
              />
            ))}
          </ul>
          {sessions.length > FIRST_SESSIONS && (
            <button type="button" onClick={() => setShowAll(!showAll)}>
              {showAll ? "Voir moins" : `Voir les ${sessions.length} recharges`}
            </button>
          )}
        </>
      )}
      {adding === "form" && (
        <ChargeForm
          vehicleId={vehicleId}
          onSaved={() => {
            setAdding(null);
            onChanged();
          }}
          onCancel={() => setAdding(null)}
        />
      )}
      {adding === "file" && (
        <ChargeImport
          vehicleId={vehicleId}
          days={days}
          onChanged={onChanged}
          onClose={() => setAdding(null)}
        />
      )}
      {adding === null && (
        <>
          <button type="button" onClick={() => setAdding("form")}>
            <Plus />
            Ajouter une recharge publique
          </button>
          <button type="button" onClick={() => setAdding("file")}>
            <FileUp />
            Importer un fichier de recharges
          </button>
        </>
      )}
      <p className="note">
        L'énergie est estimée d'après la hausse du niveau, avec 10 % de pertes, sauf si tu
        inscris celle du reçu.
        {!homeKnown &&
          " Définis ta maison dans Automatisations pour séparer les bornes publiques."}
      </p>
    </section>
  );
}

interface SessionRowProps {
  vehicleId: number;
  session: ChargeSession;
  onChanged: () => void;
}

function SessionRow({ vehicleId, session, onChanged }: SessionRowProps) {
  const [open, setOpen] = useState(false);
  const isPublic = session.at_home === false;
  const day = shortDay.format(new Date(session.ended_at));
  return (
    <li>
      <div>
        {session.at_home == null ? (
          <PlugZap aria-label="Lieu inconnu" />
        ) : isPublic ? (
          <MapPin aria-label="Borne publique" />
        ) : (
          <House aria-label="Maison" />
        )}
        <span>{day}</span>
        <span className="muted">
          {session.from_level === null
            ? "Non détectée"
            : `${session.from_level} à ${session.to_level} %`}
        </span>
        <span>{session.energy_kwh > 0 && `${oneDecimal.format(session.energy_kwh)} kWh`}</span>
        {session.at_home === true ? (
          <span>{money.format(session.cost ?? 0)}</span>
        ) : (
          <button
            type="button"
            aria-expanded={open}
            aria-label={`${session.cost === null ? "Inscrire le" : "Voir le"} coût du ${day}`}
            onClick={() => setOpen(!open)}
          >
            {session.cost === null ? "Coût ?" : money.format(session.cost)}
          </button>
        )}
      </div>
      {open && (
        <SessionCosts
          vehicleId={vehicleId}
          session={session}
          onSaved={() => {
            setOpen(false);
            onChanged();
          }}
          onCancel={() => setOpen(false)}
        />
      )}
    </li>
  );
}

interface SessionCostsProps {
  vehicleId: number;
  session: ChargeSession;
  onSaved: () => void;
  onCancel: () => void;
}

/** Un seul paiement d'ordinaire. S'il y en a plusieurs, on choisit lequel corriger. */
function SessionCosts({ vehicleId, session, onSaved, onCancel }: SessionCostsProps) {
  const { charges } = session;
  const [chosen, setChosen] = useState<PublicCharge | undefined>(charges[0]);
  return (
    <div className="session-costs">
      <p className="note">Recharge terminée le {fullDate(session.ended_at)}.</p>
      {charges.length > 1 && (
        <div className="choices two" role="radiogroup" aria-label="Paiement">
          {charges.map((charge) => (
            <label key={charge.id}>
              <input
                type="radio"
                name={`payment-${charges[0].id}`}
                checked={chosen?.id === charge.id}
                onChange={() => setChosen(charge)}
              />
              <span>{charge.network ?? money.format(charge.cost)}</span>
            </label>
          ))}
        </div>
      )}
      <ChargeForm
        key={chosen?.id}
        vehicleId={vehicleId}
        charge={chosen}
        at={session.ended_at}
        onSaved={onSaved}
        onCancel={onCancel}
      />
    </div>
  );
}
