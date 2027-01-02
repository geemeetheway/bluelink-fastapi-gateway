import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { getArrival } from "../api/insights";
import { duration } from "../format";
import { useNow } from "../hooks/useNow";
import type { Arrival, Destination } from "../types";
import { ErrorMessage } from "./ErrorMessage";
import { ShareButton } from "./ShareButton";
import { Stepper } from "./Stepper";
import { Switch } from "./Switch";

interface Props {
  vehicleId: number;
  destination: Destination;
  onDuration: (minutes: number) => void;
}

const DEPARTURES = [
  { minutes: 0, label: "Maintenant" },
  { minutes: 10, label: "10 min" },
  { minutes: 20, label: "20 min" },
  { minutes: 30, label: "30 min" },
];

/** Un message prêt à envoyer avant de partir. Rien n'est suivi, ni envoyé d'ici. */
export function ShareArrival({ vehicleId, destination, onDuration }: Props) {
  const [open, setOpen] = useState(false);
  const [leaveIn, setLeaveIn] = useState(0);
  const [named, setNamed] = useState(false);
  const [battery, setBattery] = useState(true);
  const minutes = destination.duration_minutes ?? guess(destination.distance_km);

  return (
    <details
      className="suggestions share"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Partager mon heure d'arrivée</summary>
      <div className="share-form">
        <Stepper
          label="Durée du trajet"
          value={minutes}
          min={5}
          max={1440}
          step={5}
          format={duration}
          onChange={onDuration}
        />
        {destination.duration_minutes === null && (
          <p className="flag-line">
            Estimée à 70 km/h. Ajuste-la&nbsp;: elle sera retenue pour {destination.name}.
          </p>
        )}
        <div className="choices" role="radiogroup" aria-label="Départ">
          <span className="stepper-label">Départ</span>
          {DEPARTURES.map(({ minutes: value, label }) => (
            <label key={value}>
              <input
                type="radio"
                name="leave-in"
                checked={leaveIn === value}
                onChange={() => setLeaveIn(value)}
              />
              <span>{label}</span>
            </label>
          ))}
        </div>
        <Switch label="Dire la batterie prévue" checked={battery} onChange={setBattery} />
        <Switch label="Dire où je vais" checked={named} onChange={setNamed}>
          Le nom de la destination seulement, jamais ta position.
        </Switch>
        {/* Chaque calcul peut demander la météo : rien tant que c'est fermé. */}
        {open && (
          <Message
            vehicleId={vehicleId}
            distanceKm={destination.distance_km}
            minutes={minutes}
            leaveIn={leaveIn}
            place={named ? destination.name : undefined}
            battery={battery}
          />
        )}
      </div>
    </details>
  );
}

interface MessageProps {
  vehicleId: number;
  distanceKm: number;
  minutes: number;
  leaveIn: number;
  place?: string;
  battery: boolean;
}

function Message(props: MessageProps) {
  const { vehicleId, distanceKm, minutes, leaveIn, place, battery } = props;
  const [arrival, setArrival] = useState<Arrival | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Recalculé chaque minute : le message dit l'heure de son calcul.
  const now = useNow(60_000);

  useEffect(() => {
    let cancelled = false;
    getArrival(vehicleId, {
      distance_km: distanceKm,
      duration_minutes: minutes,
      leave_in: leaveIn,
      place,
      battery,
    }).then(
      (loaded) => {
        if (cancelled) return;
        setArrival(loaded);
        setError(null);
      },
      (cause) => !cancelled && setError(errorMessage(cause)),
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId, distanceKm, minutes, leaveIn, place, battery, now]);

  if (error) return <ErrorMessage>{error}</ErrorMessage>;
  if (!arrival) return <p className="muted">Calcul en cours</p>;
  const level = arrival.arrival_level;
  return (
    <>
      <blockquote className="message">{arrival.message}</blockquote>
      {level !== null && level < 0 && (
        <p className="flag-line">
          Il faudra recharger en route, et ce temps n'est pas compté&nbsp;: allonge la durée.
        </p>
      )}
      <ShareButton text={arrival.message} />
      <p className="note">
        Envoie-le avant de partir. L'heure vient de la durée choisie, sans tenir compte de la
        circulation.
      </p>
    </>
  );
}

/** Première proposition, à ajuster : 70 km/h, aux 5 minutes près */
function guess(distanceKm: number): number {
  return Math.max(5, Math.round((distanceKm / 70) * 12) * 5);
}
