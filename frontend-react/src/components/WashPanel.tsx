import {
  CircleAlert,
  CircleCheck,
  CircleDashed,
  Droplets,
  LoaderCircle,
  Radio,
} from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { checkWash, finishWash, forgetWash, getWash } from "../api/insights";
import { until, when } from "../format";
import { useAction } from "../hooks/useAction";
import { useNow } from "../hooks/useNow";
import type { Settings } from "../hooks/useSettings";
import type { VehicleStatus, Wash, WashPart } from "../types";
import { ErrorMessage } from "./ErrorMessage";
import { Panel } from "./Panel";

interface Props {
  vehicleId: number;
  /** Chaque nouveau relevé peut changer le verdict. */
  status: VehicleStatus | null;
  settings: Settings;
  /** Vrai pendant que la voiture est interrogée */
  waking: boolean;
  onWake: () => void;
  /** Vrai quand on arrive ici par l'alerte */
  focused: boolean;
}

/** Ce que la voiture ne transmet jamais */
const BY_HAND = [
  { key: "mirrors", label: "Rétroviseurs repliés", hint: "Bouton sur la porte du conducteur" },
  { key: "wipers", label: "Essuie-glaces à OFF", hint: "À AUTO, l'eau les ferait partir" },
  { key: "port", label: "Trappe de recharge fermée" },
];

const PARTS: Record<WashPart["name"], { label: string; closed: string; open: string }> = {
  doors: { label: "Portes", closed: "Fermées", open: "Ouvertes" },
  locks: { label: "Serrures", closed: "Verrouillées", open: "Déverrouillées" },
  windows: { label: "Vitres", closed: "Fermées", open: "Ouvertes" },
  hood: { label: "Capot", closed: "Fermé", open: "Ouvert" },
  trunk: { label: "Coffre", closed: "Fermé", open: "Ouvert" },
  sunroof: { label: "Toit ouvrant", closed: "Fermé", open: "Ouvert" },
};
const SIDES = {
  front_left: "avant gauche",
  front_right: "avant droite",
  back_left: "arrière gauche",
  back_right: "arrière droite",
};

export function WashPanel(props: Props) {
  const { vehicleId, status, settings, waking, onWake, focused } = props;
  const [wash, setWash] = useState<Wash | null>(null);
  const [loaded, setLoaded] = useState(false);
  const action = useAction();
  const now = useNow(5_000);

  useEffect(() => {
    let cancelled = false;
    getWash(vehicleId).then(
      (current) => {
        if (cancelled) return;
        setWash(current);
        setLoaded(true);
      },
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId, status]);

  useEffect(() => {
    if (focused && loaded) document.getElementById("lave-auto")?.scrollIntoView();
  }, [focused, loaded]);

  if (!loaded) return null;

  const busy = action.busy || waking;
  const check = () =>
    void action
      .run(async () => setWash(await checkWash(vehicleId)))
      .then((started) => started && onWake());
  const error = action.error && <ErrorMessage>{action.error}</ErrorMessage>;

  if (!wash) {
    return (
      <Panel id="lave-auto" icon={Droplets} title="Lave-auto" state="">
        <p className="muted">
          Avant d'entrer, vérifie que rien n'est resté ouvert. L'application ne peut rien
          fermer à ta place.
        </p>
        <button type="button" className="primary" disabled={busy} onClick={check}>
          <Radio />
          Vérifier la voiture
        </button>
        {error}
      </Panel>
    );
  }

  if (Date.parse(wash.ends_at) <= now) {
    return (
      <Panel id="lave-auto" icon={Droplets} title="Lave-auto" state="Fini" tone="active">
        <p>Avant de repartir, remets&nbsp;:</p>
        <ul className="put-back">
          <li>les rétroviseurs dépliés</li>
          <li>les essuie-glaces comme avant</li>
          <li>Auto Hold, si tu l'utilises</li>
        </ul>
        <div className="pair">
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() =>
              void action.run(async () => {
                await forgetWash(vehicleId);
                setWash(null);
              })
            }
          >
            <CircleCheck />
            C'est fait
          </button>
          <button type="button" disabled={busy} onClick={check}>
            Autre lavage
          </button>
        </div>
        {error}
      </Panel>
    );
  }

  return (
    <Running
      // Un autre lavage repart avec une liste vide.
      key={wash.started_at}
      wash={wash}
      now={now}
      waking={waking}
      paused={pausedRules(settings)}
    >
      <div className="pair">
        <button
          type="button"
          className={isFresh(wash, now) ? undefined : "primary"}
          disabled={busy}
          onClick={check}
        >
          {waking ? <LoaderCircle className="spin" /> : <Radio />}
          Revérifier
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => void action.run(async () => setWash(await finishWash(vehicleId)))}
        >
          <CircleCheck />
          Lavage fini
        </button>
      </div>
      {error}
    </Running>
  );
}

/** Le serveur a pu répondre il y a plusieurs minutes : l'heure limite décide. */
function isFresh({ valid_until }: Wash, now: number): boolean {
  return valid_until !== null && now < Date.parse(valid_until);
}

interface RunningProps {
  wash: Wash;
  now: number;
  waking: boolean;
  paused: string;
  children: ReactNode;
}

function Running({ wash, now, waking, paused, children }: RunningProps) {
  const [done, toggle] = useTicks(`lave-auto:${wash.started_at}`);
  const fresh = isFresh(wash, now);
  const parts = fresh ? wash.parts : [];
  const open = parts.some((part) => part.state === "open");
  const tasks = [
    ...BY_HAND,
    ...parts
      .filter((part) => part.state === "unknown")
      .map(({ name }) => ({
        key: name,
        label: `${PARTS[name].label} : ${PARTS[name].closed.toLowerCase()}`,
        hint: "La voiture ne le dit pas",
      })),
  ];
  const left = tasks.filter((task) => !done.includes(task.key)).length;
  const ready = fresh && !open && left === 0;

  return (
    <Panel
      id="lave-auto"
      icon={Droplets}
      title="Lave-auto"
      state={ready ? "Prêt" : open ? "Pas prêt" : fresh ? `Encore ${left} à faire` : ""}
      tone={ready ? "active" : open ? "warn" : "neutral"}
    >
      <Verdict {...{ wash, now, waking, fresh, open, ready }} />
      {fresh && (
        <dl className="facts">
          {parts
            .filter((part) => part.state !== "unknown")
            .map((part) => (
              <div key={part.name}>
                <dt>{PARTS[part.name].label}</dt>
                <dd className={part.state === "open" ? "flag-line" : undefined}>
                  {partText(part)}
                </dd>
              </div>
            ))}
        </dl>
      )}
      <fieldset className="tasks">
        <legend>À faire à la main</legend>
        {tasks.map((task) => (
          <label key={task.key} className="check">
            <input
              type="checkbox"
              checked={done.includes(task.key)}
              onChange={() => toggle(task.key)}
            />
            <span>
              {task.label}
              {task.hint && <small>{task.hint}</small>}
            </span>
          </label>
        ))}
      </fieldset>
      <Conveyor />
      {children}
      {paused && (
        <p className="note">
          En pause {until(wash.ends_at, now)}&nbsp;: {paused}.
        </p>
      )}
    </Panel>
  );
}

interface VerdictProps {
  wash: Wash;
  now: number;
  waking: boolean;
  fresh: boolean;
  open: boolean;
  ready: boolean;
}

function Verdict({ wash, now, waking, fresh, open, ready }: VerdictProps) {
  const read = wash.read_at && when(wash.read_at, now);
  if (!fresh) {
    return (
      <div className="verdict" data-verdict="tight" role="status">
        {waking ? <LoaderCircle className="spin" /> : <CircleDashed />}
        <div>
          <strong>{waking ? "Vérification en cours" : "Pas de relevé récent"}</strong>
          <p>
            {waking
              ? "La voiture est interrogée. Ça peut prendre une minute."
              : `${read ? `Le dernier a été fait ${read}. ` : ""}Revérifie, ou fais le tour de l'auto.`}
          </p>
        </div>
      </div>
    );
  }
  return (
    <div className="verdict" data-verdict={open ? "tight" : "enough"} role="status">
      {open ? <CircleAlert /> : <CircleCheck />}
      <div>
        <strong>
          {ready
            ? "Prêt à entrer"
            : open
              ? "Il reste quelque chose d'ouvert"
              : "Rien d'ouvert, selon la voiture"}
        </strong>
        <p>Relevé fait {read}.</p>
      </div>
    </div>
  );
}

/** Étapes du manuel de l'Ioniq 5, chapitre « Driving your vehicle ». */
function Conveyor() {
  return (
    <details className="suggestions">
      <summary>Convoyeur&nbsp;: rester au neutre</summary>
      <ol>
        <li>Arrête Auto Hold. Pied sur le frein, relâche le frein de stationnement.</li>
        <li>Passe à N, puis lâche le frein.</li>
        <li>
          Si le tableau de bord le demande, tiens le bouton OK du volant plus d'une seconde.
        </li>
        <li>Laisse l'auto en marche et reste à bord&nbsp;: ouvrir ta porte la remet à P.</li>
      </ol>
      <p className="note">
        Étapes de l'Ioniq 5. Si ton manuel ou le lave-auto dit autre chose, suis-les.
      </p>
    </details>
  );
}

function partText({ name, state, open }: WashPart): string {
  const { closed, open: opened } = PARTS[name];
  if (state === "closed") return closed;
  if (!open.length) return opened;
  const sides = open.map((side) => SIDES[side]).join(", ");
  return `${sides[0].toUpperCase()}${sides.slice(1)} ${open.length > 1 ? "ouvertes" : "ouverte"}`;
}

function pausedRules({ config }: Settings): string {
  return [
    config?.preheat.enabled && "le préchauffage",
    config?.alert_unlocked.enabled && "l'alerte de portes",
  ]
    .filter(Boolean)
    .join(" et ");
}

/** Cases cochées, gardées si la page se recharge ou si on change d'écran. */
function useTicks(key: string): [string[], (task: string) => void] {
  const [done, setDone] = useState<string[]>(() => {
    try {
      return JSON.parse(sessionStorage.getItem(key) ?? "[]");
    } catch {
      return [];
    }
  });
  const toggle = (task: string) => {
    const next = done.includes(task) ? done.filter((t) => t !== task) : [...done, task];
    setDone(next);
    try {
      sessionStorage.setItem(key, JSON.stringify(next));
    } catch {
      // Navigation privée : les cases tiennent quand même tant que la page est ouverte.
    }
  };
  return [done, toggle];
}
