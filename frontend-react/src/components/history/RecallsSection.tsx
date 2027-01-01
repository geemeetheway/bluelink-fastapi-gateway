import {
  CircleAlert,
  CircleCheck,
  CircleHelp,
  ExternalLink,
  LoaderCircle,
  RefreshCw,
} from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { errorMessage } from "../../api/client";
import {
  answerRecall,
  checkRecalls,
  confirmVinCheck,
  getRecalls,
  saveSettings,
} from "../../api/insights";
import { fullDate, longDate, localToday } from "../../format";
import type { Settings } from "../../hooks/useSettings";
import type { Recall, RecallOverview, Vehicle } from "../../types";
import { ErrorMessage } from "../ErrorMessage";

const HYUNDAI_TOOL = "https://recall.hyundaicanada.com";

interface Props {
  vehicle: Vehicle;
  settings: Settings;
}

/**
 * Deux questions séparées : le modèle est-il visé (Transports Canada), et cette
 * voiture est-elle touchée (Hyundai, par numéro de série, vérifié à la main).
 */
export function RecallsSection({ vehicle, settings }: Props) {
  const [data, setData] = useState<RecallOverview | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const { busy, error, run } = useAction();

  useEffect(() => {
    let cancelled = false;
    getRecalls(vehicle.id)
      .then((loaded) => !cancelled && setData(loaded))
      .catch((cause) => !cancelled && setLoadError(errorMessage(cause)));
    return () => {
      cancelled = true;
    };
  }, [vehicle.id]);

  const search = (model: string, year: number) =>
    run(async () => {
      const { config } = settings;
      if (config) {
        const recalls = { ...config.recalls, model, year };
        await settings.apply(() => saveSettings(vehicle.id, { ...config, recalls }));
      }
      setData(await checkRecalls(vehicle.id));
    });

  if (!data) {
    return loadError ? (
      <ErrorMessage>{loadError}</ErrorMessage>
    ) : (
      <p className="muted">Chargement</p>
    );
  }

  const active = data.recalls.filter((recall) => !recall.replaced_by);
  const replaced = data.recalls.filter((recall) => recall.replaced_by);
  return (
    <div className="history">
      <section>
        <h2>Ton modèle</h2>
        <ModelStatus data={data} count={active.length} />
        {data.model_year === null || data.model === null || data.other_models.length > 0 ? (
          <SearchForm data={data} busy={busy} onSearch={search} />
        ) : (
          <button
            type="button"
            disabled={busy}
            onClick={() => void run(async () => setData(await checkRecalls(vehicle.id)))}
          >
            {busy ? <LoaderCircle className="spin" /> : <RefreshCw />}
            Vérifier maintenant
          </button>
        )}
        {error && <ErrorMessage>{error}</ErrorMessage>}
        <p className="note">
          Transports Canada sait quels modèles sont visés, pas quelles voitures. Seules la
          marque et l'année lui sont envoyées. Contient de l'information visée par la{" "}
          <a
            href="https://ouvert.canada.ca/fr/licence-du-gouvernement-ouvert-canada"
            target="_blank"
            rel="noreferrer"
          >
            Licence du gouvernement ouvert – Canada
          </a>
          .
        </p>
      </section>

      <CarSection
        data={data}
        active={active}
        vin={vehicle.vin}
        onConfirm={async () => setData(await confirmVinCheck(vehicle.id))}
      />

      {active.length > 0 && (
        <section>
          <h2>Rappels qui visent ton modèle</h2>
          {active.map((recall) => (
            <RecallCard
              key={recall.number}
              recall={recall}
              former={replaced.find((old) => recall.replaces.includes(old.number))}
              onAnswer={async (answer, repairedOn) =>
                setData(await answerRecall(vehicle.id, recall.number, answer, repairedOn))
              }
            />
          ))}
        </section>
      )}

      {replaced.length > 0 && (
        <section>
          <h2>Remplacés par un nouveau rappel</h2>
          <ul className="plain">
            {replaced.map((recall) => (
              <li key={recall.number}>
                <a href={recall.url} target="_blank" rel="noreferrer">
                  {recall.number}
                </a>
                , remplacé par le {recall.replaced_by}
                {recall.answer && `. Tu avais noté : ${ANSWERS[recall.answer].toLowerCase()}`}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

/** Une action à la fois, avec son erreur à côté du bouton. Retourne faux si elle échoue. */
function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<void>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (cause) {
      setError(errorMessage(cause));
      return false;
    } finally {
      setBusy(false);
    }
  }

  return { busy, error, run };
}

function ModelStatus({ data, count }: { data: RecallOverview; count: number }) {
  const { checked_at, failed } = data;
  const name = `${data.model} ${data.model_year}`;
  if (data.model === null || data.model_year === null) {
    return <p>Hyundai n'a pas donné le modèle ou l'année de ta voiture.</p>;
  }
  if (!checked_at && count === 0) {
    return failed ? (
      <p className="battery-state" data-tone="warn">
        <CircleAlert />
        <span>
          La vérification n'a pas réussi
          <small>
            Il pourrait y avoir des rappels pour {name} : on ne le sait pas encore.
          </small>
        </span>
      </p>
    ) : (
      <p>Les rappels pour {name} n'ont pas encore été vérifiés.</p>
    );
  }
  if (data.other_models.length > 0) {
    return (
      <p className="battery-state" data-tone="warn">
        <CircleHelp />
        <span>
          Aucun rappel au nom de « {name} »
          <small>
            Ta voiture porte peut-être un autre nom chez Transports Canada. Choisis-le ici,
            s'il y est.
          </small>
        </span>
      </p>
    );
  }
  return (
    <>
      <p className="headline">
        <strong>{count === 0 ? "Aucun" : count}</strong>
        <span>
          {count > 1 ? "rappels visent" : count === 1 ? "rappel vise" : "rappel trouvé pour"}{" "}
          le modèle {name}
        </span>
      </p>
      {checked_at && (
        <p className={failed ? "flag-line" : "muted"}>
          {failed
            ? `Transports Canada ne répond plus. Dernière vérification réussie : ${fullDate(checked_at)}.`
            : `Vérifié le ${fullDate(checked_at)}.`}
        </p>
      )}
    </>
  );
}

interface SearchProps {
  data: RecallOverview;
  busy: boolean;
  onSearch: (model: string, year: number) => void;
}

function SearchForm({ data, busy, onSearch }: SearchProps) {
  const names = data.other_models;
  const [model, setModel] = useState(names.length ? "" : (data.model ?? ""));
  const [year, setYear] = useState(data.model_year?.toString() ?? "");

  function submit(event: FormEvent) {
    event.preventDefault();
    onSearch(model.trim(), Number(year));
  }

  return (
    <form className="recall-search" onSubmit={submit}>
      <label className="field">
        <span>Modèle</span>
        {names.length ? (
          <select required value={model} onChange={(event) => setModel(event.target.value)}>
            <option value="">Choisir</option>
            {names.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        ) : (
          <input
            required
            maxLength={60}
            placeholder="IONIQ 5"
            value={model}
            onChange={(event) => setModel(event.target.value)}
          />
        )}
      </label>
      <label className="field">
        <span>Année</span>
        <input
          type="number"
          inputMode="numeric"
          required
          min={1990}
          max={2100}
          value={year}
          onChange={(event) => setYear(event.target.value)}
        />
      </label>
      <button type="submit" disabled={busy}>
        {busy ? <LoaderCircle className="spin" /> : <RefreshCw />}
        Chercher les rappels
      </button>
    </form>
  );
}

interface CarProps {
  data: RecallOverview;
  active: Recall[];
  vin: string | null;
  onConfirm: () => Promise<void>;
}

function CarSection({ data, active, vin, onConfirm }: CarProps) {
  const { busy, error, run } = useAction();
  const [copied, setCopied] = useState<boolean | null>(null);
  const todo = active.filter((recall) => recall.answer === "to_repair");
  const last = data.vin_checked_at && longDate(data.vin_checked_at);
  const done = data.vin_check === "ok";

  let status = { Icon: CircleHelp, tone: "warn", text: "À vérifier", detail: "" };
  if (todo.length) {
    const numbers = todo.map((recall) => recall.number).join(", ");
    status = {
      Icon: CircleAlert,
      tone: "low",
      text: "Touchée : réparation à faire",
      detail: `Rappel ${numbers}`,
    };
  } else if (data.vin_check === "open") {
    status.detail = "Ton modèle est visé. Seul Hyundai sait si ta voiture est touchée.";
  } else if (data.vin_check === "never") {
    status.detail = "Hyundai n'a jamais été consulté pour ton numéro de série.";
  } else if (data.vin_check === "due") {
    status.detail = `Dernière vérification le ${last}, il y a plus de six mois.`;
  } else {
    status = {
      Icon: CircleCheck,
      tone: "ok",
      text: "Aucune réparation à faire",
      detail: `Vérifiée chez Hyundai le ${last}. À refaire dans six mois.`,
    };
  }

  return (
    <section>
      <h2>Ta voiture</h2>
      <p className="battery-state" data-tone={status.tone}>
        <status.Icon />
        <span>
          {status.text}
          {status.detail && <small>{status.detail}</small>}
        </span>
      </p>
      {vin ? (
        <a
          className={done ? "button" : "button primary"}
          href={HYUNDAI_TOOL}
          target="_blank"
          rel="noreferrer"
          onClick={() => setCopied(copy(vin))}
        >
          <ExternalLink />
          Vérifier chez Hyundai
        </a>
      ) : (
        <p>
          Le numéro de série de ta voiture est inconnu ici. Il est sur ton certificat
          d'immatriculation, pour l'
          <a href={HYUNDAI_TOOL} target="_blank" rel="noreferrer">
            outil de Hyundai
          </a>
          .
        </p>
      )}
      {copied !== null && (
        <p className="note" role="status">
          {copied ? "Numéro de série copié. " : `Copie ce numéro à la main : ${vin}. `}
          {data.vin_check === "open"
            ? "Colle-le dans la page de Hyundai, puis note la réponse pour chaque rappel."
            : "Colle-le dans la page de Hyundai, puis reviens confirmer."}
        </p>
      )}
      {data.vin_check !== "open" && (!done || copied !== null) && (
        <button type="button" disabled={busy} onClick={() => void run(onConfirm)}>
          <CircleCheck />
          C'est vérifié aujourd'hui
        </button>
      )}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      <p className="note">
        {vin && "Ce bouton copie ton numéro de série et ouvre l'outil de Hyundai. "}
        C'est toi qui colles le numéro : l'application ne l'envoie jamais. L'outil couvre les
        voitures vendues au Canada.
      </p>
    </section>
  );
}

/** Copie immédiate : elle doit finir avant que le lien change d'onglet. */
function copy(text: string): boolean {
  const field = document.createElement("textarea");
  field.value = text;
  field.readOnly = true;
  field.style.position = "fixed";
  field.style.opacity = "0";
  document.body.append(field);
  field.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    field.remove();
  }
}

type Answer = NonNullable<Recall["answer"]>;

const ANSWERS: Record<Answer, string> = {
  clear: "Pas touchée",
  to_repair: "À réparer",
  repaired: "Réparée",
};

interface CardProps {
  recall: Recall;
  /** L'ancien rappel que celui-ci remplace, s'il est connu */
  former?: Recall;
  onAnswer: (answer: Answer, repairedOn?: string) => Promise<void>;
}

function RecallCard({ recall, former, onAnswer }: CardProps) {
  const { busy, error, run } = useAction();
  const [choice, setChoice] = useState(recall.answer);
  const [date, setDate] = useState(recall.repaired_on ?? "");

  async function choose(answer: Answer) {
    setChoice(answer);
    if (answer === "repaired") return;
    if (!(await run(() => onAnswer(answer)))) setChoice(recall.answer);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(() => onAnswer("repaired", date));
  }

  return (
    <article className="recall">
      <header>
        <h3>
          {recall.number}
          {recall.system && `, ${recall.system.toLowerCase()}`}
        </h3>
        <p className="muted">
          {recall.model} {recall.model_year}
          {recall.day && `, publié le ${longDate(recall.day)}`}
        </p>
      </header>

      {recall.replaces.length > 0 && (
        <p className="flag-line">
          Remplace le {recall.replaces.join(" et le ")}.{" "}
          {former?.answer === "repaired"
            ? "Ta voiture a été réparée pour l'ancien rappel, mais ça ne suffit peut-être plus."
            : "Une réparation faite pour l'ancien rappel peut être à refaire."}
        </p>
      )}

      {recall.issue ? (
        <dl className="recall-text">
          <Part title="Problème" text={recall.issue} />
          <Part title="Risque" text={recall.risk} />
          <Part title="Réparation" text={recall.remedy} />
          <Part title="Remarque" text={recall.note} />
        </dl>
      ) : (
        <p>Le détail n'a pas encore été reçu. Lis-le sur la page officielle.</p>
      )}
      <a href={recall.url} target="_blank" rel="noreferrer">
        Page officielle du rappel
      </a>

      <form onSubmit={submit}>
        <fieldset disabled={busy}>
          <legend>Ta voiture, selon Hyundai</legend>
          <div className="choices three">
            {(Object.keys(ANSWERS) as Answer[]).map((answer) => (
              <label key={answer}>
                <input
                  type="radio"
                  name={`recall-${recall.number}`}
                  checked={choice === answer}
                  onChange={() => void choose(answer)}
                />
                <span>{ANSWERS[answer]}</span>
              </label>
            ))}
          </div>
          {choice === "repaired" && (
            <>
              <label className="field">
                <span>Date de la réparation</span>
                <input
                  type="date"
                  required
                  max={localToday()}
                  value={date}
                  onChange={(event) => setDate(event.target.value)}
                />
              </label>
              {(recall.answer !== "repaired" || date !== recall.repaired_on) && (
                <button type="submit" className="primary">
                  Enregistrer la réparation
                </button>
              )}
            </>
          )}
        </fieldset>
      </form>
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </article>
  );
}

function Part({ title, text }: { title: string; text: string | null }) {
  if (!text) return null;
  return (
    <div>
      <dt>{title}</dt>
      <dd>{text}</dd>
    </div>
  );
}
