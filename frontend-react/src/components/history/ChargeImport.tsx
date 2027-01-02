import { FileUp, Plus, Undo2 } from "lucide-react";
import { useState } from "react";
import { importCharges, undoImport } from "../../api/insights";
import { hour, money, oneDecimal, shortDay, whole } from "../../format";
import { useAction } from "../../hooks/useAction";
import { useNow } from "../../hooks/useNow";
import type { ImportChoice, ImportLine, ImportReport } from "../../types";
import { ErrorMessage } from "../ErrorMessage";
import { Switch } from "../Switch";
import { NetworkField } from "./NetworkField";

const FIRST_LINES = 5;
const DAY_MS = 86_400_000;

interface Props {
  vehicleId: number;
  /** Période affichée dans la liste des recharges */
  days: number;
  onChanged: () => void;
  onClose: () => void;
}

/** Un fichier CSV : choisi, montré, puis ajouté. Rien n'est enregistré avant le bouton. */
export function ChargeImport({ vehicleId, days, onChanged, onClose }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [network, setNetwork] = useState("Circuit électrique");
  const [choice, setChoice] = useState<ImportChoice>({});
  const [report, setReport] = useState<ImportReport | null>(null);
  const [saved, setSaved] = useState(false);
  const { busy, error, run } = useAction();
  const now = useNow(60_000);

  function look(chosen: File, wanted: ImportChoice) {
    // Affiché tout de suite, sans attendre la réponse
    setChoice(wanted);
    return run(async () => {
      let found = await importCharges(vehicleId, chosen, wanted);
      const before = Object.keys(wanted).length === 0 && remembered(found.header);
      if (before) {
        found = await importCharges(vehicleId, chosen, before);
        setChoice(before);
      }
      setFile(chosen);
      setReport(found);
    });
  }

  async function save(chosen: File) {
    const answer = { ...choice, network: network.trim() || undefined, save: true };
    const found = await importCharges(vehicleId, chosen, answer);
    remember(found.header, choice);
    setReport(found);
    setSaved(true);
    onChanged();
  }

  const added = report?.lines.filter((line) => line.state === "new") ?? [];
  // Sans date ni montant choisis, c'est le serveur qui a reconnu les colonnes.
  const guessed = choice.start === undefined && choice.cost === undefined;

  if (saved && report) {
    return (
      <div className="import">
        <p className="headline" role="status">
          <strong>{count(added.length, "recharge ajoutée", "recharges ajoutées")}</strong>
        </p>
        {added.some((line) => now - Date.parse(line.at!) > days * DAY_MS) && (
          <p className="note">
            Certaines datent d'avant la période affichée. Choisis-en une plus longue, en haut,
            pour les voir.
          </p>
        )}
        {error && <ErrorMessage>{error}</ErrorMessage>}
        <div className="pair">
          <button type="button" className="primary" onClick={onClose}>
            Terminer
          </button>
          <button
            type="button"
            disabled={busy || report.batch === null}
            onClick={() =>
              void run(async () => {
                await undoImport(vehicleId, report.batch!);
                setSaved(false);
                setReport(null);
                onChanged();
              })
            }
          >
            <Undo2 />
            Annuler l'ajout
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="import">
      {!report && (
        <p className="note">
          Sur le site du Circuit électrique, ouvre Sessions, touche le bouton vert et exporte
          la période voulue. Le fichier CSV d'un autre réseau peut aussi fonctionner.
        </p>
      )}
      <label className="button file">
        <FileUp />
        {report && file ? file.name : "Choisir le fichier CSV"}
        <input
          type="file"
          accept=".csv,text/csv,text/comma-separated-values,application/csv,application/vnd.ms-excel,text/plain"
          disabled={busy}
          onChange={(event) => {
            const chosen = event.target.files?.[0];
            // Le même fichier peut être choisi de nouveau, après une correction.
            event.target.value = "";
            if (chosen) void look(chosen, {});
          }}
        />
      </label>
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {report && file && (
        <>
          {report.unsure_date && (
            <DateOrder
              example={report.unsure_date}
              dayFirst={choice.day_first ?? null}
              onChoose={(day_first) =>
                void look(file, { ...(guessed ? columnsOf(report) : choice), day_first })
              }
            />
          )}
          <Preview lines={report.lines} />
          <NetworkField value={network} onChange={setNetwork} />
          <ColumnChoice
            key={report.header.join()}
            report={report}
            current={guessed ? columnsOf(report) : choice}
            onChoose={(columns) => void look(file, columns)}
          />
          {report.lines.length > 0 && (
            <button
              type="button"
              className="primary"
              disabled={busy || added.length === 0 || report.day_first === null}
              onClick={() => void run(() => save(file))}
            >
              <Plus />
              {added.length === 0
                ? "Rien à ajouter"
                : `Ajouter ${count(added.length, "recharge", "recharges")}`}
            </button>
          )}
        </>
      )}
      <button type="button" onClick={onClose}>
        Annuler
      </button>
    </div>
  );
}

// ----------------------------------------------------------------------
// Ce qui a été compris
// ----------------------------------------------------------------------
function Preview({ lines }: { lines: ImportLine[] }) {
  const [showAll, setShowAll] = useState(false);
  const of = (state: ImportLine["state"]) => lines.filter((line) => line.state === state);
  const added = of("new");
  const conflicts = of("conflict");
  const skipped = of("skipped");
  const detected = added.filter((line) => line.detected).length;
  const cost = added.reduce((sum, line) => sum + line.cost!, 0);
  const energy = added.reduce((sum, line) => sum + (line.energy_kwh ?? 0), 0);

  if (lines.length === 0) return null;
  return (
    <>
      <p className="headline" role="status">
        <strong>{count(added.length, "recharge à ajouter", "recharges à ajouter")}</strong>
        {added.length > 0 && (
          <span>
            {money.format(cost)}
            {energy > 0 && ` pour ${whole.format(energy)} kWh`}
          </span>
        )}
      </p>
      <ul className="import-facts">
        {added.length > 0 && (
          <li>
            {detected > 0
              ? `${count(detected, "correspond", "correspondent")} à une recharge vue par la voiture.`
              : "Aucune ne correspond à une recharge vue par la voiture. C'est normal si elles datent d'avant l'application. Sinon, vérifie les heures."}
          </li>
        )}
        {of("known").length > 0 && (
          <li>{count(of("known").length, "est déjà inscrite", "sont déjà inscrites")}.</li>
        )}
        {of("home").length > 0 && (
          <li>
            {count(of("home").length, "a été faite", "ont été faites")} à la maison, et le coût
            est déjà compté.
          </li>
        )}
      </ul>
      {added.length > 0 && (
        <ul className="import-lines">
          {(showAll ? added : added.slice(0, FIRST_LINES)).map((line) => (
            <li key={line.line}>
              <span>
                {moment(line)}
                {line.place && <small>{line.place}</small>}
              </span>
              <span>
                {money.format(line.cost!)}
                {line.energy_kwh !== null && (
                  <small>{oneDecimal.format(line.energy_kwh)} kWh</small>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {added.length > FIRST_LINES && (
        <button type="button" onClick={() => setShowAll(!showAll)}>
          {showAll ? "Voir moins" : `Voir les ${added.length} recharges`}
        </button>
      )}
      {conflicts.map((line) => (
        <p key={line.line} className="flag-line">
          {moment(line)} : le fichier dit {money.format(line.cost!)}, mais tu as déjà inscrit{" "}
          {money.format(line.by_hand!)} à la main. Le tien est gardé. Pour prendre celui du
          fichier, efface d'abord le tien.
        </p>
      ))}
      {skipped.length > 0 && (
        <details className="suggestions">
          <summary>
            {count(skipped.length, "ligne mise de côté", "lignes mises de côté")}
          </summary>
          <ul className="import-facts">
            {skipped.map((line) => (
              <li key={line.line}>
                Ligne {line.line}
                {line.at && `, ${moment(line)}`}
                {line.cost !== null && `, ${money.format(line.cost)}`} : {line.reason}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

function moment(line: ImportLine): string {
  const at = new Date(line.at!);
  const year = at.getFullYear() === new Date().getFullYear() ? "" : ` ${at.getFullYear()}`;
  return `${shortDay.format(at)}${year}${line.has_time ? `, ${hour.format(at)}` : ""}`;
}

const count = (many: number, one: string, several: string) =>
  `${many} ${many > 1 ? several : one}`;

// ----------------------------------------------------------------------
// Ce que la personne peut corriger
// ----------------------------------------------------------------------
interface DateOrderProps {
  example: string;
  dayFirst: boolean | null;
  onChoose: (dayFirst: boolean) => void;
}

function DateOrder({ example, dayFirst, onChoose }: DateOrderProps) {
  const [first, second] = example.match(/\d+/g)!.map(Number);
  const named = (day: number, month: number) =>
    shortDay.format(new Date(2026, month - 1, day));
  return (
    <div role="radiogroup" aria-label="Ordre du jour et du mois">
      <p className="note">Dans ce fichier, « {example} », c'est quel jour ?</p>
      <div className="choices two">
        {[true, false].map((answer) => (
          <label key={String(answer)}>
            <input
              type="radio"
              name="day-first"
              checked={dayFirst === answer}
              onChange={() => onChoose(answer)}
            />
            <span>Le {answer ? named(first, second) : named(second, first)}</span>
          </label>
        ))}
      </div>
    </div>
  );
}

const COLUMNS = [
  { key: "start", label: "Date", hint: "Le début de la recharge" },
  { key: "time", label: "Heure", hint: "Seulement si elle est à part" },
  { key: "cost", label: "Montant payé", hint: "Taxes comprises" },
  { key: "energy", label: "Énergie", hint: undefined },
  { key: "place", label: "Borne ou lieu", hint: undefined },
] as const;

interface ColumnChoiceProps {
  report: ImportReport;
  current: ImportChoice;
  onChoose: (choice: ImportChoice) => void;
}

function ColumnChoice({ report, current, onChoose }: ColumnChoiceProps) {
  const missing = report.start === null || report.cost === null;
  // Reste ouvert pendant qu'on choisit, même une fois la date et le montant trouvés
  const [open, setOpen] = useState(missing);
  return (
    <details
      className="suggestions"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>{missing ? "Choisir les colonnes" : "Corriger les colonnes"}</summary>
      {missing && (
        <p className="note">
          Ce fichier n'est pas reconnu. Indique au moins la date et le montant. Ton choix sera
          retenu pour la prochaine fois.
        </p>
      )}
      {COLUMNS.map(({ key, label, hint }) => (
        <label key={key} className="field wide">
          <span>
            {label}
            {hint && <small>{hint}</small>}
          </span>
          <select
            value={current[key] ?? ""}
            onChange={(event) => {
              const { value } = event.target;
              onChoose({ ...current, [key]: value === "" ? undefined : Number(value) });
            }}
          >
            <option value="">Aucune</option>
            {report.header.map((name, index) => (
              <option key={index} value={index}>
                {name}
                {report.example[index] && ` (ex. ${report.example[index].slice(0, 30)})`}
              </option>
            ))}
          </select>
        </label>
      ))}
      <Switch
        label="Heures en temps universel (UTC)"
        checked={current.utc ?? false}
        onChange={(utc) => onChoose({ ...current, utc })}
      >
        À activer si les heures ont quatre ou cinq heures de trop.
      </Switch>
    </details>
  );
}

function columnsOf(report: ImportReport): ImportChoice {
  const { start, time, cost, energy, place, utc } = report;
  const index = (value: number | null) => value ?? undefined;
  return {
    start: index(start),
    time: index(time),
    cost: index(cost),
    energy: index(energy),
    place: index(place),
    utc,
  };
}

// ----------------------------------------------------------------------
// Les choix faits à la main, pour le prochain fichier qui a les mêmes titres
// ----------------------------------------------------------------------
const STORAGE_KEY = "import-columns";

function stored(): Record<string, ImportChoice> {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "{}");
  } catch {
    return {};
  }
}

const remembered = (header: string[]) => stored()[header.join("|")] ?? null;

function remember(header: string[], choice: ImportChoice) {
  if (choice.start === undefined) return;
  // L'ordre du jour et du mois se redemande : il dépend des dates du fichier.
  const columns = { ...choice };
  delete columns.day_first;
  try {
    const all = { ...stored(), [header.join("|")]: columns };
    localStorage.setItem(STORAGE_KEY, JSON.stringify(all));
  } catch {
    // Navigation privée : il faudra choisir de nouveau.
  }
}
