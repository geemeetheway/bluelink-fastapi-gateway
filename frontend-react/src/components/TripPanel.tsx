import {
  CircleAlert,
  CircleCheck,
  Fan,
  MapPinned,
  Plus,
  Route,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { getTripEstimate } from "../api/insights";
import type { CommandRunner } from "../hooks/useCommand";
import type { Settings } from "../hooks/useSettings";
import type { Destination, TripEstimate } from "../types";
import { ErrorMessage } from "./ErrorMessage";
import { Panel } from "./Panel";
import { ShareArrival } from "./ShareArrival";
import { Switch } from "./Switch";

interface Props {
  vehicleId: number;
  /** Une nouvelle lecture relance l'estimation */
  level: number | null;
  settings: Settings;
  command: CommandRunner;
}

const whole = new Intl.NumberFormat("fr-CA", { maximumFractionDigits: 0 });

const VERDICTS = {
  enough: { Icon: CircleCheck, text: "Tu as assez d'autonomie." },
  tight: { Icon: TriangleAlert, text: "Ça passe, mais c'est juste." },
  short: { Icon: CircleAlert, text: "Pas assez d'autonomie. Recharge avant ou en route." },
};

export function TripPanel({ vehicleId, level, settings, command }: Props) {
  const { config, update } = settings;
  const [name, setName] = useState<string | null>(null);
  const [roundTrip, setRoundTrip] = useState(true);
  const [adding, setAdding] = useState(false);
  if (!config) return null;

  const { destinations } = config;
  const selected = destinations.find((d) => d.name === name) ?? destinations[0];
  const editing = adding || destinations.length === 0;

  function add(destination: Destination) {
    const others = destinations.filter((d) => d.name !== destination.name);
    update({ destinations: [...others, destination] });
    setName(destination.name);
    setAdding(false);
  }

  return (
    <Panel icon={Route} title="Avant de partir" state="">
      {destinations.length > 0 && (
        <div className="chips" role="radiogroup" aria-label="Destination">
          {destinations.map((destination) => (
            <label key={destination.name}>
              <input
                type="radio"
                name="destination"
                checked={destination === selected}
                onChange={() => setName(destination.name)}
              />
              <span>{destination.name}</span>
            </label>
          ))}
        </div>
      )}

      {selected && !editing && (
        <>
          <Switch label="Aller-retour" checked={roundTrip} onChange={setRoundTrip} />
          <Estimate
            key={`${selected.name}-${roundTrip}-${level}`}
            vehicleId={vehicleId}
            distanceKm={selected.distance_km * (roundTrip ? 2 : 1)}
          />
          <button
            type="button"
            className="primary"
            disabled={command.busy}
            onClick={() =>
              void command.send("Climatisation", "climate/start", {
                temperature: config.preheat.temperature,
                duration_minutes: config.preheat.duration_minutes,
                defrost: config.preheat.defrost,
                heated_wheel: config.preheat.heated_wheel,
              })
            }
          >
            <Fan />
            Chauffer l'auto maintenant
          </button>
          <ShareArrival
            key={selected.name}
            vehicleId={vehicleId}
            destination={selected}
            onDuration={(duration_minutes) =>
              update({
                destinations: destinations.map((d) =>
                  d === selected ? { ...d, duration_minutes } : d,
                ),
              })
            }
          />
          <div className="pair">
            <button type="button" onClick={() => setAdding(true)}>
              <Plus />
              Ajouter
            </button>
            <button
              type="button"
              onClick={() =>
                update({ destinations: destinations.filter((d) => d !== selected) })
              }
            >
              <Trash2 />
              Retirer
            </button>
          </div>
        </>
      )}

      {editing && (
        <DestinationForm
          onAdd={add}
          onCancel={destinations.length > 0 ? () => setAdding(false) : undefined}
        />
      )}
      <a className="button" href="#voyage">
        <MapPinned />
        Planifier un long trajet
      </a>
    </Panel>
  );
}

function Estimate({ vehicleId, distanceKm }: { vehicleId: number; distanceKm: number }) {
  const [estimate, setEstimate] = useState<TripEstimate | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getTripEstimate(vehicleId, distanceKm).then(
      (result) => !cancelled && setEstimate(result),
      (cause) => !cancelled && setError(errorMessage(cause)),
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId, distanceKm]);

  if (error) return <ErrorMessage>{error}</ErrorMessage>;
  if (!estimate) return <p className="muted">Calcul en cours</p>;
  if (!estimate.verdict) {
    return (
      <p className="muted">
        Pas encore assez de données pour estimer. Il faut au moins trois journées de conduite
        et 100 km.
      </p>
    );
  }

  const { Icon, text } = VERDICTS[estimate.verdict];
  const arrival = estimate.arrival_level ?? 0;
  return (
    <div className="verdict" data-verdict={estimate.verdict} role="status">
      <Icon />
      <div>
        <strong>{text}</strong>
        <p>
          {whole.format(estimate.distance_km)} km :{" "}
          {arrival >= 0
            ? `arrivée avec environ ${arrival} %.`
            : `il manque environ ${-arrival} % de batterie.`}
        </p>
        <p className="note">
          {estimate.basis === "temperature" && estimate.temperature_c != null
            ? `Selon tes trajets autour de ${Math.round(estimate.temperature_c)} °C.`
            : "Selon ta moyenne, sans tenir compte de la température."}
        </p>
      </div>
    </div>
  );
}

interface FormProps {
  onAdd: (destination: Destination) => void;
  onCancel?: () => void;
}

function DestinationForm({ onAdd, onCancel }: FormProps) {
  const [name, setName] = useState("");
  const [distance, setDistance] = useState("");
  const [minutes, setMinutes] = useState("");

  return (
    <form
      className="destination-form"
      onSubmit={(event) => {
        event.preventDefault();
        onAdd({
          name: name.trim(),
          distance_km: Number(distance),
          duration_minutes: minutes ? Number(minutes) : null,
        });
      }}
    >
      <label>
        Destination
        <input
          type="text"
          maxLength={40}
          placeholder="Travail"
          value={name}
          onChange={(event) => setName(event.target.value)}
          pattern=".*\S.*"
          required
        />
      </label>
      <label>
        Distance, aller simple (km)
        <input
          type="number"
          inputMode="decimal"
          min={1}
          max={2000}
          step="any"
          value={distance}
          onChange={(event) => setDistance(event.target.value)}
          required
        />
      </label>
      <label>
        Durée habituelle, en minutes (facultatif)
        <input
          type="number"
          inputMode="numeric"
          min={1}
          max={1440}
          step={1}
          value={minutes}
          onChange={(event) => setMinutes(event.target.value)}
        />
      </label>
      <div className="pair">
        <button type="submit" className="primary">
          Enregistrer
        </button>
        {onCancel && (
          <button type="button" onClick={onCancel}>
            Annuler
          </button>
        )}
      </div>
    </form>
  );
}
