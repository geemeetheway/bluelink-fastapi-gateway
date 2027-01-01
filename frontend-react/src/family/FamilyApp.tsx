import {
  Clock,
  KeyRound,
  LoaderCircle,
  Lock,
  LockOpen,
  MapPin,
  RefreshCw,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorMessage, httpStatus } from "../api/client";
import { ApiKeyForm } from "../components/ApiKeyForm";
import { BatteryGauge } from "../components/BatteryGauge";
import { ChargeState } from "../components/ChargeState";
import { Confirm } from "../components/Confirm";
import { ErrorMessage } from "../components/ErrorMessage";
import { fullDate, timeAgo, UNKNOWN, withUnit } from "../format";
import { useNow } from "../hooks/useNow";
import {
  getFamily,
  loadFamilyKey,
  saveFamilyKey,
  takeInvitation,
  type FamilyCar,
  type FamilyView,
} from "./api";
import "../App.css";
import "./family.css";

const REFRESH_MS = 60_000;

/** La page d'un proche : voir l'état de la voiture, et rien d'autre. */
export default function FamilyApp() {
  const [key, setKey] = useState(() => takeInvitation() || loadFamilyKey());
  const [view, setView] = useState<FamilyView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [forgetting, setForgetting] = useState(false);
  const current = useRef(key);

  const change = useCallback((next: string) => {
    current.current = next;
    setKey(next);
    setView(null);
    setError(null);
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const next = await getFamily(key);
      if (current.current !== key) return;
      setView(next);
      setError(null);
    } catch (cause) {
      if (current.current !== key) return;
      if (httpStatus(cause) === 401) {
        // Accès retiré : rien ne doit rester à l'écran ni sur l'appareil.
        saveFamilyKey("");
        change("");
        setError("Cet accès ne fonctionne pas, ou il a été retiré. Demande un nouveau lien.");
      } else {
        setError(
          httpStatus(cause)
            ? errorMessage(cause)
            : "Pas de réponse. Vérifie que Tailscale est allumé sur cet appareil.",
        );
      }
    } finally {
      setLoading(false);
    }
  }, [key, change]);

  useEffect(() => {
    if (!key) return;
    const refresh = () => {
      if (document.visibilityState === "visible") void load();
    };
    refresh();
    const timer = setInterval(refresh, REFRESH_MS);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [key, load]);

  // Un nouveau lien ouvert pendant que la page est déjà là
  useEffect(() => {
    const onHash = () => {
      const invitation = takeInvitation();
      if (invitation) change(invitation);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [change]);

  const only = view?.cars.length === 1 ? view.cars[0] : null;

  return (
    <main className="family">
      <header className="top">
        <h1>{only?.name ?? "La voiture"}</h1>
      </header>

      {!key && (
        <ApiKeyForm
          title="Accès de la famille"
          hint="Ouvre le lien que tu as reçu, ou colle ta clé ici."
          rememberable={false}
          error={error}
          onSubmit={(next) => {
            saveFamilyKey(next);
            change(next);
          }}
        />
      )}
      {key && error && <ErrorMessage>{error}</ErrorMessage>}
      {key && !view && !error && (
        <p className="loading" role="status">
          <LoaderCircle className="spin" />
          Chargement
        </p>
      )}
      {view?.cars.length === 0 && <p className="muted">Aucun relevé pour l'instant.</p>}
      {view?.cars.map((car, index) => (
        <Car key={index} car={car} titled={!only} />
      ))}

      {key && (
        <button type="button" disabled={loading} onClick={() => void load()}>
          <RefreshCw className={loading ? "spin" : undefined} />
          Actualiser
        </button>
      )}
      {view && (
        <p className="note">
          Accès de {view.person}, en lecture seule. La voiture envoie ses données de temps en
          temps : actualiser affiche le dernier relevé, sans la réveiller.
        </p>
      )}

      {key &&
        (forgetting ? (
          <Confirm
            question="Oublier cet accès ? Il te faudra un nouveau lien pour revenir."
            action="Oublier"
            onConfirm={() => {
              saveFamilyKey("");
              setForgetting(false);
              change("");
            }}
            onCancel={() => setForgetting(false)}
          />
        ) : (
          <footer className="foot">
            <button type="button" className="quiet" onClick={() => setForgetting(true)}>
              <KeyRound />
              Oublier cet accès
            </button>
          </footer>
        ))}
      {!key && (
        <footer className="foot">
          <a className="quiet" href="#voiture">
            J'ai la clé du propriétaire
          </a>
        </footer>
      )}
    </main>
  );
}

function Car({ car, titled }: { car: FamilyCar; titled: boolean }) {
  const now = useNow(30_000);
  const located = car.latitude != null && car.longitude != null;
  const locked = car.doors_locked;

  return (
    <section className="hero" aria-label={car.name}>
      {titled && <h2>{car.name}</h2>}
      <p className="read-at">
        <Clock />
        <time dateTime={car.read_at} title={fullDate(car.read_at)}>
          Relevé {timeAgo(car.read_at, now)}
        </time>
      </p>
      <div className="hero-figures">
        <p className="level">{withUnit(car.battery_level, "%")}</p>
        <p className="range">{withUnit(car.range_km, "km")}</p>
        <ChargeState status={car} />
      </div>
      <BatteryGauge
        level={car.battery_level}
        limit={car.charge_limit}
        charging={car.is_charging === true}
      />
      <dl className="facts">
        <div>
          <dt>
            {locked === false ? <LockOpen /> : <Lock />}
            Portes
          </dt>
          <dd data-warn={locked === false}>
            {locked == null ? UNKNOWN : locked ? "Verrouillées" : "Déverrouillées"}
          </dd>
        </div>
        {located && (
          <div>
            <dt>
              <MapPin />
              Position
            </dt>
            <dd>
              <a
                href={`https://www.google.com/maps?q=${car.latitude},${car.longitude}`}
                target="_blank"
                rel="noreferrer"
              >
                Voir sur la carte
              </a>
            </dd>
          </div>
        )}
      </dl>
    </section>
  );
}
