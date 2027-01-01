import {
  Bell,
  CircleParking,
  Footprints,
  LoaderCircle,
  LocateFixed,
  TimerOff,
  Trash2,
} from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  cancelParkingReminder,
  extendParkingReminder,
  forgetParking,
  getParking,
  noteParking,
  setParkingReminder,
  writeParkingNote,
} from "../api/insights";
import { hour } from "../format";
import { useAction } from "../hooks/useAction";
import { useNow } from "../hooks/useNow";
import { usePush } from "../hooks/usePush";
import type { Settings } from "../hooks/useSettings";
import type { Parking, VehicleStatus } from "../types";
import { ErrorMessage } from "./ErrorMessage";
import { Panel } from "./Panel";

interface Props {
  vehicleId: number;
  /** Une nouvelle lecture peut montrer que la voiture est repartie. */
  status: VehicleStatus | null;
  settings: Settings;
  /** Vrai quand on arrive ici par l'alerte */
  focused: boolean;
  onNoted: () => void;
}

const DURATIONS = [
  { minutes: 30, label: "30 min" },
  { minutes: 60, label: "1 h" },
  { minutes: 120, label: "2 h" },
  { minutes: 180, label: "3 h" },
];
const EXTENSIONS = [
  { minutes: 15, label: "+15 min" },
  { minutes: 30, label: "+30 min" },
  { minutes: 60, label: "+1 h" },
];
const LEADS = [5, 10, 15, 30];

export function ParkingPanel({ vehicleId, status, settings, focused, onNoted }: Props) {
  const [parking, setParking] = useState<Parking | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [locating, setLocating] = useState(false);
  const action = useAction();
  const now = useNow(15_000);

  const reload = useCallback(
    () =>
      getParking(vehicleId).then(
        (current) => {
          setParking(current);
          setLoaded(true);
        },
        () => undefined,
      ),
    [vehicleId],
  );

  // L'alerte peut prolonger ou annuler le rappel pendant que la page est ouverte.
  useEffect(() => {
    void reload();
    const onVisible = () => {
      if (document.visibilityState === "visible") void reload();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [reload, status]);

  const ready = loaded && status !== null;
  useEffect(() => {
    if (focused && ready) document.getElementById("stationnement")?.scrollIntoView();
  }, [focused, ready]);

  const save = (request: () => Promise<Parking | null>) =>
    action.run(async () => setParking(await request()));

  async function note() {
    setLocating(true);
    await save(async () => noteParking(vehicleId, await locate()));
    setLocating(false);
    onNoted();
  }

  if (!loaded) return null;
  if (!parking) {
    return (
      <Panel id="stationnement" icon={CircleParking} title="Stationnement" state="">
        <p className="muted">
          Retrouve ta voiture, et reçois une alerte avant la fin du parcomètre.
        </p>
        <button
          type="button"
          className="primary"
          disabled={locating}
          onClick={() => void note()}
        >
          {locating ? <LoaderCircle className="spin" /> : <LocateFixed />}
          {locating ? "Recherche de ta position" : "Noter ma place"}
        </button>
        {action.error && <ErrorMessage>{action.error}</ErrorMessage>}
      </Panel>
    );
  }

  const ended = parking.ends_at !== null && new Date(parking.ends_at).getTime() <= now;
  return (
    <Panel
      id="stationnement"
      icon={CircleParking}
      title="Stationnement"
      state={
        parking.ends_at
          ? ended
            ? `Fini depuis ${when(parking.ends_at, now, "")}`
            : `Fin ${when(parking.ends_at, now)}`
          : `Depuis ${hour.format(new Date(parking.parked_at))}`
      }
      tone={ended ? "warn" : parking.ends_at ? "active" : "neutral"}
    >
      <fieldset className="parking" disabled={action.busy}>
        <legend className="sr-only">Rappel de stationnement</legend>
        {parking.ends_at ? (
          <>
            <p>{alertText(parking, now)}</p>
            <div className="quick">
              {EXTENSIONS.map(({ minutes, label }) => (
                <button
                  key={minutes}
                  type="button"
                  aria-label={`Prolonger le rappel de ${label.slice(1)}`}
                  onClick={() => void save(() => extendParkingReminder(vehicleId, minutes))}
                >
                  {label}
                </button>
              ))}
            </div>
            <p className="note">Prolonger le rappel ne paie pas le parcomètre.</p>
            <button
              type="button"
              onClick={() => void save(() => cancelParkingReminder(vehicleId))}
            >
              <TimerOff />
              Annuler le rappel
            </button>
          </>
        ) : (
          <ReminderForm
            settings={settings}
            onSet={(reminder) => void save(() => setParkingReminder(vehicleId, reminder))}
          />
        )}
        <Delivery parking={parking} onEnabled={() => void reload()} />
      </fieldset>

      <Place
        key={parking.parked_at}
        parking={parking}
        now={now}
        onNote={(text) => void save(() => writeParkingNote(vehicleId, text))}
      />
      <button
        type="button"
        className="quiet"
        disabled={action.busy}
        onClick={() =>
          void save(async () => {
            await forgetParking(vehicleId);
            return null;
          })
        }
      >
        <Trash2 />
        Effacer ma place
      </button>
      {action.error && <ErrorMessage>{action.error}</ErrorMessage>}
    </Panel>
  );
}

interface ReminderFormProps {
  settings: Settings;
  onSet: (reminder: { minutes?: number; until?: string; lead_minutes: number }) => void;
}

function ReminderForm({ settings: { config, update }, onSet }: ReminderFormProps) {
  const [until, setUntil] = useState("");
  const lead_minutes = config?.parking_lead_minutes ?? 15;

  function send(event: FormEvent) {
    event.preventDefault();
    onSet({ until, lead_minutes });
  }

  return (
    <>
      <p id="parking-duration">Pour combien de temps&nbsp;?</p>
      <div className="quick" role="group" aria-labelledby="parking-duration">
        {DURATIONS.map(({ minutes, label }) => (
          <button key={minutes} type="button" onClick={() => onSet({ minutes, lead_minutes })}>
            {label}
          </button>
        ))}
      </div>
      <form className="until" onSubmit={send}>
        <label className="field">
          <span>Ou jusqu'à</span>
          <input
            type="time"
            value={until}
            onChange={(event) => setUntil(event.target.value)}
            required
          />
        </label>
        {until && <button type="submit">Régler</button>}
      </form>
      <label className="field">
        <span>M'avertir</span>
        <select
          value={lead_minutes}
          onChange={(event) => update({ parking_lead_minutes: Number(event.target.value) })}
        >
          {LEADS.map((minutes) => (
            <option key={minutes} value={minutes}>
              {minutes} min avant
            </option>
          ))}
        </select>
      </label>
    </>
  );
}

/** L'alerte arrivera-t-elle quelque part ? */
function Delivery({ parking, onEnabled }: { parking: Parking; onEnabled: () => void }) {
  const push = usePush();
  const nowhere = parking.devices === 0;
  return (
    <>
      {push.state !== "on" && push.state !== "loading" && (
        <p className={nowhere ? "flag-line" : "note"}>
          {nowhere
            ? "Aucun appareil ne reçoit les alertes : ce rappel ne sonnerait nulle part."
            : "Les alertes vont à un autre appareil, pas à celui-ci."}
          {push.state === "unsupported" &&
            " Ouvre la page par ton adresse Tailscale (https) pour les recevoir ici."}
          {push.state === "blocked" &&
            " Ton navigateur les bloque : autorise-les dans les réglages du site."}
        </p>
      )}
      {push.state === "off" && (
        <button type="button" onClick={() => void push.enable().then(onEnabled)}>
          <Bell />
          Recevoir les alertes ici
        </button>
      )}
      {push.error && <ErrorMessage>{push.error}</ErrorMessage>}
      <p className="note">
        L'alerte part de ton ordinateur à la maison. S'il est éteint ou sans Internet, elle
        n'arrive pas&nbsp;: si une contravention est en jeu, mets aussi une alarme.
      </p>
    </>
  );
}

interface PlaceProps {
  parking: Parking;
  now: number;
  onNote: (text: string) => void;
}

function Place({ parking, now, onNote }: PlaceProps) {
  const [note, setNote] = useState(parking.note ?? "");
  const save = () => {
    if (note.trim() !== (parking.note ?? "")) onNote(note);
  };
  return (
    <div className="parking">
      <label className="field wide">
        <span>Étage, numéro ou repère</span>
        <input
          type="text"
          maxLength={120}
          autoComplete="off"
          placeholder="P2, rangée C"
          value={note}
          onChange={(event) => setNote(event.target.value)}
          onBlur={save}
          onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
        />
      </label>
      {parking.latitude !== null && (
        <a
          className="button"
          href={`https://www.google.com/maps/dir/?api=1&destination=${parking.latitude}%2C${parking.longitude}&travelmode=walking`}
          target="_blank"
          rel="noreferrer"
        >
          <Footprints />
          M'y rendre à pied
        </a>
      )}
      <p className="note">{sourceText(parking, now)}</p>
    </div>
  );
}

function sourceText({ position_source, position_at, accuracy_m }: Parking, now: number) {
  if (position_source === "phone") {
    return accuracy_m === null
      ? "Position de ton téléphone."
      : `Position de ton téléphone, à ${accuracy_m} m près.`;
  }
  const allow = "Autorise la position pour ce site, pour noter l'endroit exact.";
  return position_source === "car" && position_at
    ? `Position de la voiture, relevée ${when(position_at, now)}. ${allow}`
    : `Position inconnue. ${allow}`;
}

function alertText({ alert_at, alerted }: Parking, now: number): string {
  if (alerted) return "L'alerte est partie.";
  return alert_at ? `Alerte ${when(alert_at, now)}.` : "";
}

const day = new Intl.DateTimeFormat("fr-CA", { day: "numeric", month: "long" });

/** « à 15 h 30 », « demain à 1 h 00 » ou « le 3 janvier à 9 h 00 » */
function when(iso: string, now: number, today = "à "): string {
  const date = new Date(iso);
  const time = `à ${hour.format(date)}`;
  const tomorrow = new Date(now);
  tomorrow.setDate(tomorrow.getDate() + 1);
  if (date.toDateString() === new Date(now).toDateString()) return today + hour.format(date);
  if (date.toDateString() === tomorrow.toDateString()) return `demain ${time}`;
  return `le ${day.format(date).replace(/^1 /, "1er ")} ${time}`;
}

/** Position de l'appareil. Nulle si elle est refusée, absente ou trop lente à venir. */
function locate(): Promise<GeolocationCoordinates | null> {
  return new Promise((resolve) => {
    if (!navigator.geolocation) return resolve(null);
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => resolve(coords),
      () => resolve(null),
      { enableHighAccuracy: true, timeout: 10_000, maximumAge: 0 },
    );
  });
}
