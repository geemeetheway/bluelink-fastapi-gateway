import { Download, House, Map as MapIcon, MapPin, MapPinOff, Trash2 } from "lucide-react";
import { lazy, Suspense, useState } from "react";
import { errorMessage } from "../../api/client";
import { deleteAllTrips, deleteTrip, exportTrips, getTrips } from "../../api/insights";
import { dayName, hour, oneDecimal, whole } from "../../format";
import type { Settings } from "../../hooks/useSettings";
import type { Trip } from "../../types";
import { ErrorMessage } from "../ErrorMessage";
import { Loaded } from "./Loaded";

const TripMap = lazy(() => import("./TripMap"));
const FIRST_DAYS = 7;

const RETENTION = [
  { days: 30, label: "30 jours" },
  { days: 90, label: "90 jours" },
  { days: 365, label: "1 an" },
  { days: null, label: "Toujours" },
];

interface Props {
  vehicleId: number;
  days: number;
  settings: Settings;
}

export function TripsSection({ vehicleId, days, settings }: Props) {
  const [version, setVersion] = useState(0);
  const { config, update } = settings;

  return (
    <>
      <Loaded load={getTrips} vehicleId={vehicleId} days={days} version={version}>
        {(trips) => (
          <Trips
            trips={trips}
            vehicleId={vehicleId}
            onChange={() => setVersion(version + 1)}
          />
        )}
      </Loaded>
      {config && (
        <div className="choices retention" role="radiogroup" aria-label="Conservation">
          <span className="stepper-label">Garder les lieux</span>
          {RETENTION.map(({ days: kept, label }) => (
            <label key={label}>
              <input
                type="radio"
                name="retention"
                checked={config.position_days === kept}
                onChange={() => update({ position_days: kept })}
              />
              <span>{label}</span>
            </label>
          ))}
          <p className="note">
            Après ce délai, les lieux sont effacés du serveur. Les distances restent.
          </p>
        </div>
      )}
    </>
  );
}

function groupByDay(trips: Trip[]): Map<string, Trip[]> {
  const days = new Map<string, Trip[]>();
  for (const trip of trips) {
    const day = dayName(trip.arrived_at);
    days.set(day, [...(days.get(day) ?? []), trip]);
  }
  return days;
}

interface TripsProps {
  trips: Trip[];
  vehicleId: number;
  onChange: () => void;
}

function Trips({ trips, vehicleId, onChange }: TripsProps) {
  const [mapShown, setMapShown] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [confirming, setConfirming] = useState<number | "all" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }

  function erase(action: () => Promise<unknown>) {
    setConfirming(null);
    void run(async () => {
      await action();
      onChange();
    });
  }

  if (trips.length === 0) {
    return (
      <section>
        <h2>Trajets</h2>
        <p className="muted">
          Aucun trajet sur cette période. Ils apparaissent quand l'odomètre avance entre deux
          relevés.
        </p>
      </section>
    );
  }

  const byDay = groupByDay(trips);
  const visible = [...byDay].slice(0, showAll ? undefined : FIRST_DAYS);
  const distance = trips.reduce((sum, trip) => sum + trip.distance_km, 0);
  const selected = trips.find((trip) => trip.id === selectedId) ?? null;
  const mappable = trips.some((trip) => trip.arrival);

  return (
    <section>
      <h2>Trajets</h2>
      <p className="headline">
        <strong>{whole.format(distance)} km</strong>
        <span>
          en {trips.length} trajet{trips.length > 1 && "s"}
        </span>
      </p>

      {mapShown && mappable && (
        <Suspense fallback={<p className="muted">Chargement de la carte</p>}>
          <TripMap trips={trips} selected={selected} />
        </Suspense>
      )}
      {mappable && !mapShown && (
        <>
          <button type="button" className="primary" onClick={() => setMapShown(true)}>
            <MapIcon />
            Afficher la carte
          </button>
          <p className="note">
            La carte vient d'OpenStreetMap, qui verra la région affichée. Tes trajets restent
            sur ton serveur.
          </p>
        </>
      )}
      {mapShown && selected && (
        <button type="button" onClick={() => setSelectedId(null)}>
          Voir tous les arrêts
        </button>
      )}

      {visible.map(([day, items]) => (
        <div key={day} className="trip-day">
          <h3>
            {day}
            <span className="muted">
              {whole.format(items.reduce((sum, trip) => sum + trip.distance_km, 0))} km
            </span>
          </h3>
          <ul className="trips">
            {items.map((trip) => (
              <li key={trip.id}>
                {confirming === trip.id ? (
                  <Confirm
                    question="Effacer ce trajet et son lieu ?"
                    onConfirm={() => erase(() => deleteTrip(vehicleId, trip.id))}
                    onCancel={() => setConfirming(null)}
                  />
                ) : (
                  <TripRow
                    trip={trip}
                    pressed={mapShown && trip.id === selectedId}
                    onShow={() => {
                      setMapShown(true);
                      setSelectedId(trip.id === selectedId ? null : trip.id);
                    }}
                    onDelete={() => setConfirming(trip.id)}
                  />
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
      {byDay.size > FIRST_DAYS && (
        <button type="button" onClick={() => setShowAll(!showAll)}>
          {showAll ? "Voir moins" : `Voir les ${trips.length} trajets`}
        </button>
      )}

      {confirming === "all" ? (
        <Confirm
          question="Effacer tous les trajets et tous les lieux, pour toujours ?"
          onConfirm={() => erase(() => deleteAllTrips(vehicleId))}
          onCancel={() => setConfirming(null)}
        />
      ) : (
        <div className="pair">
          <button type="button" onClick={() => void run(() => exportTrips(vehicleId))}>
            <Download />
            Exporter
          </button>
          <button type="button" onClick={() => setConfirming("all")}>
            <Trash2 />
            Tout effacer
          </button>
        </div>
      )}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      <p className="note">
        L'heure est celle de l'arrivée. Les trajets sont déduits de l'odomètre : un court arrêt
        peut manquer, et la ligne sur la carte n'est pas la route suivie.
      </p>
    </section>
  );
}

interface RowProps {
  trip: Trip;
  pressed: boolean;
  onShow: () => void;
  onDelete: () => void;
}

function TripRow({ trip, pressed, onShow, onDelete }: RowProps) {
  const Icon = trip.at_home ? House : trip.arrival ? MapPin : MapPinOff;
  const time = hour.format(new Date(trip.arrived_at));
  return (
    <>
      <button
        type="button"
        className="trip"
        aria-pressed={pressed}
        disabled={!trip.arrival}
        onClick={onShow}
      >
        <Icon
          aria-label={trip.at_home ? "Maison" : trip.arrival ? "Ailleurs" : "Lieu effacé"}
        />
        <span>
          <span className="sr-only">Arrivée à </span>
          {time}
        </span>
        <span className="muted">
          {trip.energy_kwh != null && `≈ ${oneDecimal.format(trip.energy_kwh)} kWh`}
        </span>
        <span>{whole.format(trip.distance_km)} km</span>
      </button>
      <button
        type="button"
        className="icon-only"
        aria-label={`Effacer le trajet arrivé à ${time}`}
        onClick={onDelete}
      >
        <Trash2 />
      </button>
    </>
  );
}

interface ConfirmProps {
  question: string;
  onConfirm: () => void;
  onCancel: () => void;
}

function Confirm({ question, onConfirm, onCancel }: ConfirmProps) {
  return (
    <div className="confirm-block">
      <p className="confirm">{question}</p>
      <div className="pair">
        <button type="button" className="danger" onClick={onConfirm}>
          <Trash2 />
          Effacer
        </button>
        <button type="button" autoFocus onClick={onCancel}>
          Annuler
        </button>
      </div>
    </div>
  );
}
