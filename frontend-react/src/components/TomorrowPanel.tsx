import {
  CalendarDays,
  CircleAlert,
  CircleCheck,
  CircleHelp,
  PlugZap,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { getTomorrow } from "../api/insights";
import { localToday, oneDecimal, shortDay, whole } from "../format";
import type { Settings } from "../hooks/useSettings";
import type { Tomorrow, VehicleStatus } from "../types";
import { ErrorMessage } from "./ErrorMessage";
import { Panel } from "./Panel";

interface Props {
  vehicleId: number;
  /** Une nouvelle lecture change la réponse. */
  status: VehicleStatus | null;
  settings: Settings;
  /** Vrai quand on arrive ici par l'alerte */
  focused: boolean;
}

const VERDICTS = {
  enough: { Icon: CircleCheck, tone: "enough", state: "Ça suffit" },
  tight: { Icon: TriangleAlert, tone: "tight", state: "C'est juste" },
  plug: { Icon: PlugZap, tone: "tight", state: "Branche ce soir" },
  raise: { Icon: PlugZap, tone: "tight", state: "Monte la limite" },
  short: { Icon: CircleAlert, tone: "short", state: "Recharge en route" },
};
const MISSING = {
  level: "Le niveau de la batterie est inconnu.",
  distance:
    "Pas encore assez de journées connues pour deviner ta distance. Choisis une destination, ou reviens dans quelques semaines.",
  consumption: "Il faut au moins trois journées de conduite et 100 km pour estimer.",
};

export function TomorrowPanel({ vehicleId, status, settings, focused }: Props) {
  const { config, update } = settings;
  const [result, setResult] = useState<Tomorrow | null>(null);
  const [error, setError] = useState<string | null>(null);
  const choice = config?.tomorrow;
  const [destination, setDestination] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getTomorrow(vehicleId, destination).then(
      (loaded) => {
        if (cancelled) return;
        setResult(loaded);
        setError(null);
      },
      (cause) => !cancelled && setError(errorMessage(cause)),
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId, destination, status]);

  const ready = result !== null;
  useEffect(() => {
    if (focused && ready) document.getElementById("demain")?.scrollIntoView();
  }, [focused, ready]);

  if (!config || (!result && !error)) return null;
  const day = result?.day;
  const saved = choice && choice.day === day ? choice.destination : "";
  const selected = destination ?? saved;

  function choose(name: string) {
    if (!day) return;
    setDestination(name);
    // Retenu pour l'alerte de ce soir. Après-demain, retour à l'habitude.
    update({ tomorrow: name ? { day, destination: name } : null });
  }

  const verdict = result?.verdict ? VERDICTS[result.verdict] : null;
  return (
    <Panel
      id="demain"
      icon={CalendarDays}
      title={day ? dayTitle(day) : "Demain"}
      state={verdict?.state ?? ""}
      tone={verdict ? (verdict.tone === "enough" ? "active" : "warn") : "neutral"}
    >
      {config.destinations.length > 0 && (
        <div className="chips" role="radiogroup" aria-label="Où vas-tu demain ?">
          {["", ...config.destinations.map(({ name }) => name)].map((name) => (
            <label key={name}>
              <input
                type="radio"
                name="tomorrow"
                checked={selected === name}
                onChange={() => choose(name)}
              />
              <span>{name || "Comme d'habitude"}</span>
            </label>
          ))}
        </div>
      )}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {result?.missing && (
        <p className="verdict">
          <CircleHelp />
          <span className="muted">{MISSING[result.missing]}</span>
        </p>
      )}
      {result && verdict && (
        <>
          <div className="verdict" data-verdict={verdict.tone} role="status">
            <verdict.Icon />
            <div>
              <strong>{headline(result)}</strong>
              <p>{levels(result)}</p>
            </div>
          </div>
          <Basis result={result} />
        </>
      )}
      <p className="note">
        <a href="#automatisations">
          {config.plug_reminder.enabled && config.plug_reminder.when === "tomorrow"
            ? "Changer le rappel du soir"
            : "Recevoir la réponse le soir"}
        </a>
      </p>
    </Panel>
  );
}

const weekday = new Intl.DateTimeFormat("fr-CA", { weekday: "long" });
const dayOf = (day: string) => weekday.format(new Date(`${day}T12:00`));
/** Après minuit, la journée à prévoir est déjà commencée. */
const dayTitle = (day: string) =>
  `${day === localToday() ? "Aujourd'hui" : "Demain"}, ${dayOf(day)}`;
const degrees = (value: number) => `${whole.format(value).replace("-", "−")} °C`;

function headline({ distance_km, temperature_c, day }: Tomorrow): string {
  if (Math.round(distance_km!) === 0) return `D'habitude, tu roules peu le ${dayOf(day)}.`;
  const cold = temperature_c === null ? "" : `, à ${degrees(temperature_c)}`;
  return `Environ ${whole.format(distance_km!)} km${cold}`;
}

function levels(result: Tomorrow): string {
  const { level, morning_level, return_level, plugged, verdict, charge_to } = result;
  const morning = plugged
    ? `Branchée, elle devrait être à ${morning_level} % demain matin`
    : `${level} % maintenant, ${morning_level} % demain matin`;
  if (verdict === "short") {
    return `${morning}. C'est trop pour une seule charge : prévois une recharge en route.`;
  }
  const back =
    return_level! >= 0
      ? `${return_level} % au retour`
      : `il manquerait ${-return_level!} % au retour`;
  const what =
    verdict === "raise"
      ? ` Il faut ${charge_to} % au départ : monte la limite de recharge${plugged ? "" : " et branche-la"}.`
      : "";
  return `${morning}, et ${back}.${what}`;
}

function Basis({ result }: { result: Tomorrow }) {
  const { correction, past } = result;
  const change = Math.round((correction - 1) * 100);
  return (
    <details className="suggestions">
      <summary>Sur quoi ça repose</summary>
      <ul className="advice">
        <li>{distanceBasis(result)}</li>
        <li>{consumptionBasis(result)}</li>
        {change !== 0 && (
          <li>
            {change > 0 ? "Augmentée" : "Réduite"} de {Math.abs(change)} %, d'après les
            dernières prédictions.
          </li>
        )}
        {!result.plugged && (
          <li>Perte d'ici demain matin&nbsp;: {oneDecimal.format(result.night_loss!)} %.</li>
        )}
        <li>Tu veux garder {result.reserve_percent} % au retour.</li>
      </ul>
      {past.length > 0 && (
        <table>
          <caption>Ce qui était prévu, et ce qui s'est passé</caption>
          <thead>
            <tr>
              <th scope="col">Jour</th>
              <th scope="col">Prévu</th>
              <th scope="col">Réel</th>
            </tr>
          </thead>
          <tbody>
            {past.map((item) => (
              <tr key={item.day}>
                <th scope="row">{shortDay.format(new Date(`${item.day}T12:00`))}</th>
                <td>
                  {oneDecimal.format(item.energy_kwh)} kWh
                  <small>{whole.format(item.distance_km)} km</small>
                </td>
                <td>
                  {oneDecimal.format(item.actual_energy_kwh)} kWh
                  <small>{whole.format(item.actual_distance_km)} km</small>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </details>
  );
}

function distanceBasis(result: Tomorrow): string {
  const { distance_km, distance_basis, destination, days_known, day } = result;
  const km = `${whole.format(distance_km!)} km`;
  if (distance_basis === "destination") return `Aller-retour, ${destination} : ${km}.`;
  const days = {
    weekday: `${days_known} derniers ${dayOf(day)}s`,
    workdays: `${days_known} derniers jours de semaine`,
    weekend: `${days_known} derniers jours de fin de semaine`,
  }[distance_basis!];
  return `Distance : ${km} ou moins, 4 fois sur 5, dans tes ${days}.`;
}

function consumptionBasis({ per_100_km, basis, temperature_c }: Tomorrow): string {
  const source = {
    temperature: `tes journées autour de ${degrees(temperature_c ?? 0)}`,
    recent: "ton dernier mois",
    average: "ta moyenne de l'année",
  }[basis!];
  return `Consommation : ${oneDecimal.format(per_100_km!)} kWh aux 100 km, selon ${source}.`;
}
