import { CalendarClock, RefreshCw, Undo2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { isCancelled } from "../agenda";
import { getAgenda } from "../api/insights";
import { when } from "../format";
import { useAction } from "../hooks/useAction";
import type { Agenda, PlannedPreheat, VehicleConfig } from "../types";
import type { Settings } from "../hooks/useSettings";
import { ErrorMessage } from "./ErrorMessage";
import { Stepper } from "./Stepper";
import { Switch } from "./Switch";

interface Props {
  vehicleId: number;
  config: VehicleConfig;
  update: Settings["update"];
}

const CHOICES = [
  { which: "place", label: "Avec un lieu" },
  { which: "keyword", label: "Marqués #auto" },
  { which: "all", label: "Tous" },
] as const;
const SHOWN = 4;

export function AgendaSettings({ vehicleId, config, update }: Props) {
  const rule = config.agenda;
  const [agenda, setAgenda] = useState<Agenda | null>(null);
  const action = useAction();
  const change = (changes: Partial<VehicleConfig["agenda"]>) =>
    update({ agenda: { ...rule, ...changes } });

  // Chaque réglage change la liste. Le serveur l'enregistre un peu après l'écran.
  const settings = JSON.stringify([rule, config.preheat]);
  useEffect(() => {
    let cancelled = false;
    const timer = setTimeout(
      () =>
        getAgenda(vehicleId).then(
          (loaded) => !cancelled && setAgenda(loaded),
          () => undefined,
        ),
      agenda ? 1_200 : 0,
    );
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
    // `agenda` ne sert qu'à charger sans attendre la première fois.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [vehicleId, settings]);

  if (!agenda) return null;
  if (!agenda.configured && !rule.enabled) {
    return (
      <p className="note">
        Pour chauffer l'auto avant tes rendez-vous, ajoute l'adresse privée de ton agenda à{" "}
        <code>CALENDAR_URL</code>, dans le fichier <code>.env</code> de ton serveur.
      </p>
    );
  }

  function setEnabled(enabled: boolean) {
    // Sans météo, la condition de température ne peut pas être vérifiée.
    const below_c = config.weather_enabled ? config.preheat.below_c : null;
    update({ agenda: { ...rule, enabled }, preheat: { ...config.preheat, below_c } });
  }

  return (
    <>
      <Switch
        label="Chauffer l'auto avant mes rendez-vous"
        checked={rule.enabled}
        onChange={setEnabled}
      >
        Lit ton agenda sans rien y changer. Jamais pour une journée entière ou une rencontre en
        ligne.
      </Switch>
      {rule.enabled && (
        <>
          <div className="choices" role="radiogroup" aria-label="Rendez-vous qui comptent">
            <span className="stepper-label">Lesquels</span>
            {CHOICES.map(({ which, label }) => (
              <label key={which}>
                <input
                  type="radio"
                  name="agenda-which"
                  checked={rule.which === which}
                  onChange={() => change({ which })}
                />
                <span>{label}</span>
              </label>
            ))}
          </div>
          <Stepper
            label="Trajet"
            value={rule.travel_minutes}
            min={5}
            max={180}
            step={5}
            format={(value) => `${value} min`}
            onChange={(travel_minutes) => change({ travel_minutes })}
          />
          <p className="note">
            Écris #auto 45 dans un rendez-vous pour un trajet de 45 minutes. Un rendez-vous
            marqué #auto compte toujours.
          </p>
          <Upcoming agenda={agenda} rule={rule} onChange={change} />
          {agenda.error && <ErrorMessage>{agenda.error}</ErrorMessage>}
          {agenda.configured && (
            <button
              type="button"
              disabled={action.busy}
              onClick={() =>
                void action.run(async () => setAgenda(await getAgenda(vehicleId, true)))
              }
            >
              <RefreshCw className={action.busy ? "spin" : undefined} />
              Relire l'agenda
            </button>
          )}
          {action.error && <ErrorMessage>{action.error}</ErrorMessage>}
        </>
      )}
    </>
  );
}

interface UpcomingProps {
  agenda: Agenda;
  rule: VehicleConfig["agenda"];
  onChange: (changes: Partial<VehicleConfig["agenda"]>) => void;
}

function Upcoming({ agenda, rule, onChange }: UpcomingProps) {
  const [now] = useState(Date.now);
  if (!agenda.configured) {
    return (
      <p className="flag-line">
        L'adresse de ton agenda manque&nbsp;: <code>CALENDAR_URL</code> est vide dans le
        fichier <code>.env</code> de ton serveur.
      </p>
    );
  }
  const others = agenda.appointments - agenda.planned.length;
  return (
    <div className="upcoming">
      <h3>Sept prochains jours</h3>
      {agenda.planned.length === 0 ? (
        <p className="muted">
          {agenda.appointments === 0
            ? "Aucun rendez-vous à heure fixe."
            : `Aucun de tes ${agenda.appointments} rendez-vous ne compte avec ce choix.`}
        </p>
      ) : (
        <ul>
          {agenda.planned.slice(0, SHOWN).map((item) => (
            <li key={`${item.appointment_at} ${item.title}`}>
              <CalendarClock />
              <div>
                <strong>{item.title || "Sans titre"}</strong>
                <p className="muted">{describe(item, rule, now)}</p>
              </div>
              <CancelButton item={item} rule={rule} onChange={onChange} />
            </li>
          ))}
        </ul>
      )}
      {agenda.planned.length > 0 && others > 0 && (
        <p className="note">
          {others === 1 ? "Un autre rendez-vous ne compte" : `${others} autres ne comptent`}{" "}
          pas.
        </p>
      )}
    </div>
  );
}

interface CancelButtonProps {
  item: PlannedPreheat;
  rule: VehicleConfig["agenda"];
  onChange: UpcomingProps["onChange"];
}

/** Annuler ou remettre un seul préchauffage. L'agenda, lui, ne change pas. */
export function CancelButton({ item, rule, onChange }: CancelButtonProps) {
  const cancelled = isCancelled(item, rule);
  return (
    <button
      type="button"
      aria-label={`${cancelled ? "Remettre" : "Annuler"} le préchauffage : ${item.title || "sans titre"}`}
      onClick={() => {
        const start = Date.parse(item.appointment_at);
        // Les heures passées ne servent plus.
        const kept = rule.cancelled.filter(
          (at) => Date.parse(at) > Date.now() && Date.parse(at) !== start,
        );
        onChange({ cancelled: cancelled ? kept : [...kept, item.appointment_at] });
      }}
    >
      {cancelled ? <Undo2 /> : <X />}
      {cancelled ? "Remettre" : "Annuler"}
    </button>
  );
}

function describe(item: PlannedPreheat, rule: VehicleConfig["agenda"], now: number): string {
  const text = when(item.appointment_at, now);
  const starts = `${text[0].toUpperCase()}${text.slice(1)}.`;
  if (isCancelled(item, rule)) return `${starts} Préchauffage annulé.`;
  if (item.state === "covered") return `${starts} Un autre préchauffage s'en occupe.`;
  return `${starts} Chauffage ${when(item.preheat_at, now)}, départ ${when(item.departs_at, now)}.`;
}
