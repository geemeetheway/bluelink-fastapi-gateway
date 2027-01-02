import { Route } from "lucide-react";
import { useState } from "react";
import { planTrip } from "../../api/planner";
import { useAction } from "../../hooks/useAction";
import type { CommandRunner } from "../../hooks/useCommand";
import type { Settings } from "../../hooks/useSettings";
import type { Place, TripPlan, TripRequest, VehicleConfig, VehicleStatus } from "../../types";
import { ErrorMessage } from "../ErrorMessage";
import { Stepper } from "../Stepper";
import { Switch } from "../Switch";
import { PlacePicker } from "./PlacePicker";
import { PlanResult } from "./PlanResult";

interface Props {
  vehicleId: number;
  status: VehicleStatus | null;
  config: VehicleConfig;
  update: Settings["update"];
  command: CommandRunner | null;
  search: boolean;
  /** Des réglages partent vers le serveur : le calcul les attend. */
  saving: boolean;
  onPlanned: () => void;
}

type Origin = "car" | "home" | "place";

const CAUTIONS = [
  { value: 0, label: "Aucune" },
  { value: 10, label: "10 %" },
  { value: 20, label: "20 %" },
  { value: 30, label: "30 %" },
];

/** Ce qui a servi au calcul, gardé avec son résultat */
export interface Planned {
  plan: TripPlan;
  request: TripRequest;
  hurried: boolean;
}

export function TripForm(props: Props) {
  const { vehicleId, status, config, update, command, search, saving, onPlanned } = props;
  const carKnown = status?.latitude != null;
  const homeKnown = config.home_latitude != null;
  const [origin, setOrigin] = useState<Origin>(
    carKnown ? "car" : homeKnown ? "home" : "place",
  );
  const [start, setStart] = useState<Place | null>(null);
  const [destination, setDestination] = useState<Place | null>(null);
  const [chosenLevel, setLevel] = useState<number | null>(null);
  const level = chosenLevel ?? status?.battery_level ?? 80;
  const [arrival, setArrival] = useState(config.reserve_percent);
  const [later, setLater] = useState(false);
  const [leaving, setLeaving] = useState("");
  const [hurried, setHurried] = useState<boolean | null>(null);
  const [planned, setPlanned] = useState<Planned | null>(null);
  const { busy, error, run } = useAction();

  const missing =
    destination === null
      ? "Choisis une destination."
      : origin === "place" && start === null
        ? "Choisis un départ."
        : later && !leaving
          ? "Choisis l'heure du départ."
          : hurried === null
            ? "Dis si tu es pressé."
            : null;

  async function submit() {
    if (!destination || hurried === null) return;
    const request: TripRequest = {
      origin: origin === "place" ? point(start!) : origin,
      destination: point(destination),
      start_level: level,
      arrival_level: arrival,
      departs_at: later ? new Date(leaving).toISOString() : null,
    };
    setPlanned(null);
    setPlanned({ plan: await planTrip(vehicleId, request), request, hurried });
    onPlanned();
  }

  const origins: [Origin, string, boolean][] = [
    ["car", "La voiture", carKnown],
    ["home", "La maison", homeKnown],
    ["place", "Ailleurs", true],
  ];
  const planner = config.planner;

  return (
    <>
      <div className="trip-form">
        <div className="choices" role="radiogroup" aria-label="Départ">
          <span className="stepper-label">Départ</span>
          {origins
            .filter(([, , known]) => known)
            .map(([value, label]) => (
              <label key={value}>
                <input
                  type="radio"
                  name="origin"
                  checked={origin === value}
                  onChange={() => setOrigin(value)}
                />
                <span>{label}</span>
              </label>
            ))}
        </div>
        {origin === "place" && (
          <PlacePicker
            label="Point de départ"
            value={start}
            onChange={setStart}
            search={search}
          />
        )}
        <PlacePicker
          label="Destination"
          value={destination}
          onChange={setDestination}
          search={search}
        />
        <Stepper
          label="Batterie au départ"
          value={level}
          min={5}
          max={100}
          step={5}
          format={percent}
          onChange={setLevel}
        />
        <Stepper
          label="Batterie à l'arrivée"
          value={arrival}
          min={config.reserve_percent}
          max={80}
          step={5}
          format={percent}
          onChange={setArrival}
        />
        <Switch label="Partir plus tard" checked={later} onChange={setLater} />
        {later && (
          <label className="field wide">
            <span>Heure du départ</span>
            <input
              type="datetime-local"
              value={leaving}
              onChange={(event) => setLeaving(event.target.value)}
            />
          </label>
        )}
        <div className="choices two" role="radiogroup" aria-label="Es-tu pressé ?">
          <span className="stepper-label">Es-tu pressé&nbsp;?</span>
          <label>
            <input
              type="radio"
              name="hurried"
              checked={hurried === false}
              onChange={() => setHurried(false)}
            />
            <span>Non, le moins cher</span>
          </label>
          <label>
            <input
              type="radio"
              name="hurried"
              checked={hurried === true}
              onChange={() => setHurried(true)}
            />
            <span>Oui, coût et temps</span>
          </label>
        </div>
        <details className="suggestions">
          <summary>Réglages du voyage</summary>
          <div className="trip-settings">
            <Switch
              label="Superchargeurs de Tesla"
              checked={planner.tesla}
              onChange={(tesla) => update({ planner: { ...planner, tesla } })}
            >
              Avec l'adaptateur de Hyundai. Certains n'acceptent que les Tesla&nbsp;: vérifie
              dans l'application de Tesla.
            </Switch>
            <div className="choices" role="radiogroup" aria-label="Marge de prudence">
              <span className="stepper-label">Marge de prudence</span>
              {CAUTIONS.map(({ value, label }) => (
                <label key={value}>
                  <input
                    type="radio"
                    name="caution"
                    checked={planner.caution_percent === value}
                    onChange={() =>
                      update({ planner: { ...planner, caution_percent: value } })
                    }
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
            <p className="note">
              Ajoutée à la consommation prévue. Choisis-en plus s'il vente ou s'il neige.
            </p>
          </div>
        </details>
        <button
          type="button"
          className="primary"
          disabled={busy || saving || missing !== null}
          onClick={() => void run(submit)}
        >
          <Route />
          {busy ? "Calcul en cours" : "Planifier"}
        </button>
        {missing && <p className="note">{missing}</p>}
        {error && <ErrorMessage>{error}</ErrorMessage>}
      </div>
      {planned && (
        <PlanResult
          planned={planned}
          config={config}
          update={update}
          command={command}
          onHurried={(next) => setPlanned({ ...planned, hurried: next })}
        />
      )}
    </>
  );
}

const percent = (value: number) => `${value} %`;
const point = ({ latitude, longitude }: Place) => ({ latitude, longitude });
