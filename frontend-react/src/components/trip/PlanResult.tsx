import {
  ArrowLeftRight,
  CircleAlert,
  ExternalLink,
  Fan,
  Map as MapIcon,
  Navigation,
  TriangleAlert,
  Zap,
} from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { onGoogleMaps, stationApp } from "../../apps";
import { copy } from "../../clipboard";
import { duration, longDate, money, oneDecimal, when, whole } from "../../format";
import type { CommandRunner } from "../../hooks/useCommand";
import { useNow } from "../../hooks/useNow";
import type { Settings } from "../../hooks/useSettings";
import type { TripPlan, TripRequest, TripRoute, TripStop, VehicleConfig } from "../../types";
import { Switch } from "../Switch";
import type { Planned } from "./TripForm";

const PlanMap = lazy(() => import("./PlanMap"));

interface Props {
  planned: Planned;
  config: VehicleConfig;
  update: Settings["update"];
  command: CommandRunner | null;
  onHurried: (hurried: boolean) => void;
}

export function PlanResult({ planned, ...rest }: Props) {
  const { plan, hurried } = planned;
  const top = useRef<HTMLDivElement>(null);
  const route = hurried ? plan.balanced : plan.cheapest;

  // Le résultat arrive sous un long formulaire.
  useEffect(() => {
    top.current?.scrollIntoView({ block: "start" });
  }, [plan]);

  return (
    <div ref={top} className="plan" role="region" aria-label="Plan du voyage">
      {plan.verdict === "no_history" && (
        <p className="flag">
          <CircleAlert />
          <span>
            Pas encore assez de données pour estimer la consommation. Il faut au moins trois
            journées de conduite et 100 km.
          </span>
        </p>
      )}
      {plan.verdict === "impossible" && <Impossible plan={plan} />}
      {route && <RouteDetails planned={planned} route={route} {...rest} />}
      <Sources plan={plan} />
    </div>
  );
}

function Impossible({ plan }: { plan: TripPlan }) {
  return (
    <p className="flag">
      <CircleAlert />
      <span>
        <strong>Ce trajet ne passe pas avec les bornes connues.</strong> En gardant{" "}
        {plan.reserve} % de réserve, tu te rendrais à environ{" "}
        {whole.format(plan.stuck_after_km ?? 0)} km sur {whole.format(plan.distance_km)}.{" "}
        {plan.level_needed != null
          ? `En partant avec ${plan.level_needed} %, ça passerait.`
          : "Même avec une batterie pleine, il manque une borne rapide en route."}
      </span>
    </p>
  );
}

interface RouteProps extends Props {
  route: TripRoute;
}

function RouteDetails(props: RouteProps) {
  const { planned, route, config, onHurried } = props;
  const { plan, request, hurried } = planned;
  const now = useNow(60_000);
  const [mapShown, setMapShown] = useState(false);
  // Sans heure choisie, le départ est celui du calcul.
  const [computedAt] = useState(() => Date.now());
  const leaves = request.departs_at ? Date.parse(request.departs_at) : computedAt;
  const at = (minutes: number) => when(new Date(leaves + minutes * 60_000).toISOString(), now);
  const other = hurried ? plan.cheapest! : plan.balanced!;

  return (
    <>
      <p className="headline">
        <strong>{duration(route.minutes)}</strong>
        <span>
          {route.stops.length === 0
            ? "sans arrêt"
            : `dont ${duration(route.charging_minutes)} de recharge, ${cost(route)}`}
        </span>
      </p>
      <p>
        {whole.format(route.distance_km)} km. Arrivée {at(route.minutes)}, avec environ{" "}
        {route.arrival_level} % de batterie.
      </p>
      <div className="other">
        <p>{compare(route, other, hurried)}</p>
        {!same(route, other) && (
          <button type="button" className="quiet" onClick={() => onHurried(!hurried)}>
            <ArrowLeftRight />
            Voir ce plan
          </button>
        )}
      </div>
      <Warnings plan={plan} route={route} weather={config.weather_enabled} />

      {route.stops.length > 0 && (
        <ol className="stops">
          {route.stops.map((stop, index) => (
            <StopLine
              key={`${stop.latitude},${stop.longitude}`}
              stop={stop}
              number={index + 1}
              arrives={at(stop.after_minutes)}
            />
          ))}
        </ol>
      )}

      <a
        className="button primary"
        href={directions(request, route)}
        target="_blank"
        rel="noreferrer"
      >
        <Navigation />
        Ouvrir dans Google Maps
      </a>
      <p className="note">Google recevra alors ta destination et tes arrêts.</p>
      <Preheat {...props} />
      <button type="button" onClick={() => setMapShown(!mapShown)}>
        <MapIcon />
        {mapShown ? "Fermer la carte" : "Voir sur la carte"}
      </button>
      {mapShown && (
        <>
          <Suspense fallback={<p className="muted">Chargement de la carte</p>}>
            <PlanMap route={route} />
          </Suspense>
          <p className="note">
            Les images viennent d'OpenStreetMap, qui voit donc la région affichée.
          </p>
        </>
      )}
    </>
  );
}

function StopLine({
  stop,
  number,
  arrives,
}: {
  stop: TripStop;
  number: number;
  arrives: string;
}) {
  const power = stop.power_kw
    ? `${whole.format(stop.power_kw)} kW`
    : "puissance inconnue, calculée comme 50 kW";
  return (
    <li>
      <span className="number" aria-hidden="true">
        {number}
      </span>
      <div>
        <h3>{stop.name}</h3>
        <p className="muted">
          {[
            stop.address,
            `${stop.network ?? "Réseau inconnu"}, ${power}`,
            `${stop.ports} borne${stop.ports > 1 ? "s" : ""}`,
          ]
            .filter(Boolean)
            .join(". ")}
        </p>
        <p className="charge">
          <Zap />
          <span>
            <strong>
              {stop.arrival_level} à {stop.departure_level} %, {duration(stop.minutes)}
            </strong>
            , {stop.cost == null ? "prix inconnu" : money.format(stop.cost)}
          </span>
        </p>
        {stop.cost == null && stop.pricing && (
          <p className="note">Prix affiché&nbsp;: {stop.pricing}</p>
        )}
        <p>
          Arrivée {arrives}, au kilomètre {whole.format(stop.km)}.
        </p>
        <Availability stop={stop} />
        {stop.plug === "tesla" && (
          <p className="note">
            Avec ton adaptateur. Vérifie dans l'application de Tesla que cette station accepte
            les autres voitures.
          </p>
        )}
        <p className="note">
          {stop.backup
            ? `Si elle est prise : ${stop.backup.name}, à ${oneDecimal.format(stop.backup.km)} km.`
            : "Aucune autre borne rapide à moins de 15 km : vérifie qu'elle est libre avant d'y aller."}
          {stop.hours && ` Heures : ${stop.hours}.`}
        </p>
      </div>
    </li>
  );
}

/** L'état d'une borne en ce moment n'existe que dans l'application de son réseau. */
function Availability({ stop }: { stop: TripStop }) {
  const [copied, setCopied] = useState(false);
  const app = stationApp(stop);
  if (!app) return null;
  return (
    <>
      <a
        className="button"
        href={app.link}
        target={app.link.startsWith("intent:") ? undefined : "_blank"}
        rel="noreferrer"
        onClick={() => setCopied(copy(stop.address || stop.name))}
      >
        <ExternalLink />
        Libre&nbsp;? Ouvrir {app.name}
      </a>
      <p className="note" role="status">
        {copied
          ? "Adresse copiée : colle-la dans la recherche de l'application."
          : "L'adresse se copie en même temps, pour la chercher dans l'application."}
      </p>
      {app.name === "Tesla" && (
        <a className="button" href={onGoogleMaps(stop)} target="_blank" rel="noreferrer">
          <ExternalLink />
          Libre&nbsp;? Voir dans Google Maps
        </a>
      )}
    </>
  );
}

interface WarningsProps {
  plan: TripPlan;
  route: TripRoute;
  weather: boolean;
}

function Warnings({ plan, route, weather }: WarningsProps) {
  const highest = Math.max(0, ...route.stops.map((stop) => stop.departure_level));
  const lines = [
    plan.ferry && "Ce trajet prend un traversier. L'attente et l'horaire ne sont pas comptés.",
    plan.temperature_c == null &&
      `La température n'est pas prise en compte${weather ? "" : " : la météo est désactivée dans Automatisations"}. Par temps froid, ajoute de la prudence.`,
    plan.temperature_c != null &&
      plan.basis === "average" &&
      `Aucune journée assez semblable à ${Math.round(plan.temperature_c)} °C dans tes données : la consommation est ajustée au jugé.`,
    highest > 90 &&
      `Une recharge monte à ${highest} %, plus lentement et plus cher après 90 % : la prochaine borne utile est loin.`,
    route.stops.length > 0 &&
      plan.level_without_stop != null &&
      `En partant avec ${plan.level_without_stop} %, aucun arrêt ne serait nécessaire.`,
  ].filter((line): line is string => Boolean(line));
  if (!lines.length) return null;
  return (
    <ul className="warnings">
      {lines.map((line) => (
        <li key={line} className="flag">
          <TriangleAlert />
          <span>{line}</span>
        </li>
      ))}
    </ul>
  );
}

function Preheat({ planned, config, update, command }: RouteProps) {
  const leaving = planned.request.departs_at;
  const { planner, preheat } = config;
  if (!command) return null;
  if (!leaving) {
    return (
      <button
        type="button"
        disabled={command.busy}
        onClick={() =>
          void command.send("Climatisation", "climate/start", {
            temperature: preheat.temperature,
            duration_minutes: preheat.duration_minutes,
            defrost: preheat.defrost,
            heated_wheel: preheat.heated_wheel,
          })
        }
      >
        <Fan />
        Chauffer l'auto maintenant
      </button>
    );
  }
  const planned_at =
    planner.preheat_for !== null && Date.parse(planner.preheat_for) === Date.parse(leaving);
  return (
    <Switch
      label="Préchauffer pour ce départ"
      checked={planned_at}
      onChange={(on) => update({ planner: { ...planner, preheat_for: on ? leaving : null } })}
    >
      Une seule fois, {preheat.duration_minutes} minutes avant, à {preheat.temperature} °C.
    </Switch>
  );
}

function Sources({ plan }: { plan: TripPlan }) {
  return (
    <div className="note sources">
      <p>
        {plan.per_100_km != null &&
          `Calculé avec ${oneDecimal.format(plan.per_100_km)} kWh aux 100 km, ${BASIS[plan.basis!]}${
            plan.temperature_c != null ? `, à ${Math.round(plan.temperature_c)} °C` : ""
          }, prudence de ${plan.caution_percent} % comprise. La réserve de ${plan.reserve} % est gardée partout. `}
        Le trafic, les côtes et le vent ne sont pas comptés.
      </p>
      <p>
        Bornes&nbsp;: liste du {longDate(plan.stations_at)}. Elle ne dit pas si une borne est
        libre&nbsp;: vérifie dans l'application du réseau. Prix du Circuit électrique relevés
        le {longDate(plan.prices_on)}, taxes comprises; ils sont indexés au début de chaque
        année. Carte du {longDate(plan.map_at)}.
      </p>
    </div>
  );
}

const BASIS = {
  long_trips: "selon tes longs trajets",
  temperature: "selon tes journées à cette température",
  average: "selon ta moyenne",
};

function cost(route: TripRoute): string {
  const unknown = route.unknown_costs;
  if (!unknown) return money.format(route.cost);
  const missing = `${unknown} arrêt${unknown > 1 ? "s" : ""} à prix inconnu`;
  return route.cost > 0 ? `${money.format(route.cost)} plus ${missing}` : missing;
}

const same = (a: TripRoute, b: TripRoute) =>
  a.minutes === b.minutes && a.cost === b.cost && a.stops.length === b.stops.length;

/** L'autre plan, par rapport à celui qui est montré */
function compare(route: TripRoute, other: TripRoute, hurried: boolean): string {
  if (same(route, other)) return "Pressé ou non, c'est le même plan.";
  const who = hurried ? "Si tu n'étais pas pressé" : "Si tu étais pressé";
  const time = difference(other.minutes - route.minutes, duration);
  if (route.unknown_costs || other.unknown_costs) {
    return `${who} : ${time}, ${cost(other)}.`;
  }
  const dollars = difference(other.cost - route.cost, (value) => money.format(value));
  return `${who} : ${time}, ${dollars}.`;
}

function difference(value: number, format: (value: number) => string): string {
  if (Math.abs(value) < 0.5) return "autant";
  return `${format(Math.abs(value))} de ${value > 0 ? "plus" : "moins"}`;
}

/** Sans départ quand c'est la voiture : le téléphone part d'où il est. */
function directions(request: TripRequest, route: TripRoute): string {
  const text = ({ latitude, longitude }: { latitude: number; longitude: number }) =>
    `${latitude},${longitude}`;
  const url = new URL("https://www.google.com/maps/dir/?api=1&travelmode=driving");
  if (request.origin !== "car") {
    const [latitude, longitude] = route.shape[0];
    url.searchParams.set("origin", text({ latitude, longitude }));
  }
  url.searchParams.set("destination", text(request.destination));
  if (route.stops.length) {
    url.searchParams.set("waypoints", route.stops.map(text).join("|"));
  }
  return url.toString();
}
