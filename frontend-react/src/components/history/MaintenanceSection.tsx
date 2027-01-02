import { BookOpen, Check, CircleAlert, Download, Paperclip, Pencil, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { errorMessage } from "../../api/client";
import * as api from "../../api/insights";
import { longDate, money, whole, yearlyDate } from "../../format";
import { useAction } from "../../hooks/useAction";
import type { Settings } from "../../hooks/useSettings";
import type {
  MaintenanceEntry,
  MaintenanceItem,
  MaintenanceOverview,
  MaintenanceSuggestion,
  TireSet,
  VehicleConfig,
} from "../../types";
import { ErrorMessage } from "../ErrorMessage";
import { EntryForm, ItemForm, TireForm } from "../maintenance/forms";
import { SEASONS } from "../maintenance/seasons";

const MANUAL =
  "https://ownersmanual.hyundai.com/full_webhelp/NE1/2024/en_US/id638b3ce41d6.html";
const TIRE_LAW =
  "https://www.quebec.ca/transports/circulation-securite-routiere/periode-hivernale/pneus-hiver";
const FIRST_LINES = 8;

interface Props {
  vehicleId: number;
  settings: Settings;
}

/** Ce que chaque partie de l'écran partage. Un seul formulaire est ouvert à la fois. */
interface Shared {
  vehicleId: number;
  data: MaintenanceOverview;
  opened: string | null;
  open: (form: string | null) => void;
  /** Affiche la réponse du serveur, tout recalculé, et ferme le formulaire. */
  show: (overview: MaintenanceOverview) => void;
  save: (request: Promise<MaintenanceOverview>) => Promise<void>;
}

export function MaintenanceSection({ vehicleId, settings }: Props) {
  const [data, setData] = useState<MaintenanceOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [opened, open] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .getMaintenance(vehicleId)
      .then((loaded) => !cancelled && setData(loaded))
      .catch((cause) => !cancelled && setError(errorMessage(cause)));
    return () => {
      cancelled = true;
    };
  }, [vehicleId]);

  if (error) return <ErrorMessage>{error}</ErrorMessage>;
  if (!data) return <p className="muted">Chargement</p>;

  const show = (overview: MaintenanceOverview) => {
    setData(overview);
    open(null);
  };
  const shared: Shared = {
    vehicleId,
    data,
    opened,
    open,
    show,
    save: async (request) => show(await request),
  };
  return (
    <div className="history">
      <Items {...shared} />
      <Tires
        {...shared}
        config={settings.config}
        onDates={async (maintenance) => {
          const { config } = settings;
          if (!config) return;
          await settings.apply(() => api.saveSettings(vehicleId, { ...config, maintenance }));
          setData(await api.getMaintenance(vehicleId));
        }}
      />
      <Log {...shared} />
    </div>
  );
}

// --- À faire ------------------------------------------------------------
function Items(shared: Shared) {
  const { vehicleId, data, opened, open, save } = shared;
  const [draft, setDraft] = useState<MaintenanceSuggestion | undefined>(undefined);

  function add(suggestion?: MaintenanceSuggestion) {
    setDraft(suggestion);
    open("item");
  }

  return (
    <section>
      <h2>Entretien</h2>
      <p className="muted">
        {data.odometer_km === null
          ? "L'odomètre n'est pas encore connu : seules les dates comptent."
          : `Odomètre : ${whole.format(data.odometer_km)} km`}
      </p>
      {data.items.length > 0 && (
        <ul className="tasks">
          {data.items.map((item) => (
            <Item key={item.id} item={item} {...shared} />
          ))}
        </ul>
      )}

      {opened === "item" ? (
        <div className="task">
          <h3>{draft ? "Suivre cet entretien" : "Nouvel entretien"}</h3>
          <ItemForm
            key={draft?.name}
            item={draft}
            onSave={(item) => save(api.addMaintenanceItem(vehicleId, item))}
            onCancel={() => open(null)}
          />
        </div>
      ) : (
        <>
          {data.suggestions.length > 0 && (
            <details className="suggestions" open={data.items.length === 0}>
              <summary>
                <BookOpen />
                Suggestions du manuel
              </summary>
              <ul className="trips">
                {data.suggestions.map((suggestion) => (
                  <li key={suggestion.name}>
                    <span>
                      {suggestion.name}
                      <small>{interval(suggestion)}</small>
                    </span>
                    <button
                      type="button"
                      aria-label={`Suivre : ${suggestion.name}`}
                      onClick={() => add(suggestion)}
                    >
                      Suivre
                    </button>
                  </li>
                ))}
              </ul>
              <p className="note">
                Intervalles du{" "}
                <a href={MANUAL} target="_blank" rel="noreferrer">
                  manuel américain de l'Ioniq 5 2024
                </a>
                , en usage normal. Le manuel canadien peut différer&nbsp;: vérifie le tien
                avant de t'y fier. Tout reste modifiable.
              </p>
            </details>
          )}
          <button type="button" onClick={() => add()}>
            <Plus />
            Ajouter un autre entretien
          </button>
        </>
      )}
    </section>
  );
}

function interval({
  every_km,
  every_months,
}: Pick<MaintenanceItem, "every_km" | "every_months">) {
  return `Tous les ${[
    every_km && `${whole.format(every_km)} km`,
    every_months && `${every_months} mois`,
  ]
    .filter(Boolean)
    .join(" ou ")}`;
}

function whenDue(item: MaintenanceItem): string {
  const { state, remaining_km: km, due_on } = item;
  const passed = due_on !== null && new Date(`${due_on}T00:00`) <= new Date();
  if (state === "late") {
    return [
      km !== null && km < 0 && `Dépassé de ${whole.format(-km)} km`,
      km === 0 && "À faire maintenant",
      passed && `À faire depuis le ${longDate(due_on)}`,
    ]
      .filter(Boolean)
      .join(". ");
  }
  const parts = [
    km !== null && `dans ${whole.format(km)} km`,
    due_on && `d'ici le ${longDate(due_on)}`,
  ];
  const text = parts.filter(Boolean).join(" ou ");
  return text ? text[0].toUpperCase() + text.slice(1) : "L'odomètre n'est pas encore connu";
}

function Item({ item, ...shared }: Shared & { item: MaintenanceItem }) {
  const { vehicleId, data, opened, open, show, save } = shared;
  const logged = data.log.some((entry) => entry.item_id === item.id);
  return (
    <li className="task" data-state={item.state}>
      <div>
        <h3>{item.name}</h3>
        <p className="due">
          {item.state !== "ok" && <CircleAlert />}
          {whenDue(item)}
        </p>
        <div className="wear" aria-hidden="true">
          <span style={{ width: `${item.used * 100}%` }} />
        </div>
        <p className="muted">
          {interval(item)}. Dernière fois&nbsp;: {longDate(item.last_on)}, à{" "}
          {whole.format(item.last_km)} km.
        </p>
        {item.note && <p className="note">{item.note}</p>}
      </div>
      {opened === `done:${item.id}` ? (
        <EntryForm
          vehicleId={vehicleId}
          link={{ item_id: item.id }}
          odometer={data.odometer_km}
          submit="Noter"
          onSaved={show}
          onCancel={() => open(null)}
        />
      ) : opened === `item:${item.id}` ? (
        <ItemForm
          item={item}
          logged={logged}
          onSave={(changed) => save(api.changeMaintenanceItem(vehicleId, item.id, changed))}
          onDelete={() => save(api.deleteMaintenanceItem(vehicleId, item.id))}
          onCancel={() => open(null)}
        />
      ) : (
        <div className="pair">
          <button
            type="button"
            className={item.state === "ok" ? undefined : "primary"}
            aria-label={`C'est fait : ${item.name}`}
            onClick={() => open(`done:${item.id}`)}
          >
            <Check />
            C'est fait
          </button>
          <button
            type="button"
            aria-label={`Modifier : ${item.name}`}
            onClick={() => open(`item:${item.id}`)}
          >
            <Pencil />
            Modifier
          </button>
        </div>
      )}
    </li>
  );
}

// --- Pneus --------------------------------------------------------------
const CHANGES = {
  winter: { soon: "Pneus d'hiver à prévoir", late: "Pneus d'hiver à poser" },
  summer: { soon: "Pneus d'été à remettre", late: "Pneus d'été à remettre" },
};

interface TiresProps extends Shared {
  config: VehicleConfig | null;
  onDates: (maintenance: VehicleConfig["maintenance"]) => Promise<void>;
}

function Tires({ config, onDates, ...shared }: TiresProps) {
  const { vehicleId, data, opened, open, save } = shared;
  const change = data.tire_change;
  return (
    <section>
      <h2>Pneus</h2>
      {change && (
        <p className="battery-state" data-tone={change.state === "late" ? "low" : "warn"}>
          <CircleAlert />
          <span>
            {CHANGES[change.to][change.state]}
            {change.to === "winter" && (
              <small>Obligatoires au Québec du 1er décembre au 15 mars.</small>
            )}
          </span>
        </p>
      )}
      {data.tires.length === 0 && opened !== "tires" && (
        <p>
          Ajoute tes pneus d'été et d'hiver&nbsp;: l'application compte les kilomètres de
          chaque jeu et te rappelle le changement de saison.
        </p>
      )}
      {data.tires.length > 0 && (
        <ul className="tasks">
          {data.tires.map((tires) => (
            <TireRow key={tires.id} tires={tires} {...shared} />
          ))}
        </ul>
      )}
      {opened === "tires" ? (
        <div className="task">
          <h3>Nouveau jeu de pneus</h3>
          <TireForm
            onSave={(tires) => save(api.addTires(vehicleId, tires))}
            onCancel={() => open(null)}
          />
        </div>
      ) : (
        <button type="button" onClick={() => open("tires")}>
          <Plus />
          Ajouter un jeu de pneus
        </button>
      )}
      {config && data.tires.length > 0 && (
        <ReminderDates rule={config.maintenance} onChange={onDates} />
      )}
    </section>
  );
}

function TireRow({ tires, ...shared }: Shared & { tires: TireSet }) {
  const { vehicleId, data, opened, open, show, save } = shared;
  const { Icon, label } = SEASONS[tires.season];
  const noneMounted = !data.tires.some((set) => set.mounted);
  const status = tires.mounted
    ? `Sur la voiture depuis le ${longDate(tires.mounted_on!)}`
    : tires.retired
      ? "Ne sert plus"
      : noneMounted
        ? "Note la pose pour commencer à compter"
        : "Rangé";
  return (
    <li className="task" data-mounted={tires.mounted}>
      <div className="tire">
        <Icon aria-label={label} />
        <div>
          <h3>{tires.name}</h3>
          <p className="muted">{status}</p>
        </div>
        <p className="tire-km">{whole.format(tires.km)} km</p>
      </div>
      {opened === `mount:${tires.id}` ? (
        <EntryForm
          vehicleId={vehicleId}
          link={{ tire_set_id: tires.id }}
          odometer={data.odometer_km}
          submit="Noter"
          onSaved={show}
          onCancel={() => open(null)}
        />
      ) : opened === `tires:${tires.id}` ? (
        <TireForm
          tires={tires}
          onSave={(changed) => save(api.changeTires(vehicleId, tires.id, changed))}
          onDelete={
            tires.mounted_on === null
              ? () => save(api.deleteTires(vehicleId, tires.id))
              : undefined
          }
          onCancel={() => open(null)}
        />
      ) : (
        <div className="pair">
          {!tires.mounted && !tires.retired && (
            <button
              type="button"
              className={noneMounted || data.tire_change?.to === tires.season ? "primary" : ""}
              aria-label={`C'est posé : ${tires.name}`}
              onClick={() => open(`mount:${tires.id}`)}
            >
              <Check />
              C'est posé
            </button>
          )}
          <button
            type="button"
            aria-label={`Modifier : ${tires.name}`}
            onClick={() => open(`tires:${tires.id}`)}
          >
            <Pencil />
            Modifier
          </button>
        </div>
      )}
    </li>
  );
}

const WINTER_DATES = ["10-01", "10-15", "11-01", "11-15"];
const SUMMER_DATES = ["03-16", "04-01", "04-15", "05-01"];

interface DatesProps {
  rule: VehicleConfig["maintenance"];
  onChange: TiresProps["onDates"];
}

function ReminderDates({ rule, onChange }: DatesProps) {
  const { error, run } = useAction();
  const field = (label: string, key: "winter_on" | "summer_on", dates: string[]) => (
    <label className="field">
      <span>{label}</span>
      <select
        value={rule[key]}
        onChange={(event) => void run(() => onChange({ ...rule, [key]: event.target.value }))}
      >
        {[...new Set([...dates, rule[key]])].sort().map((date) => (
          <option key={date} value={date}>
            {yearlyDate(date)}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <div className="task-form">
      <h3>Rappel du changement de saison</h3>
      {field("Pneus d'hiver, dès le", "winter_on", WINTER_DATES)}
      {field("Pneus d'été, dès le", "summer_on", SUMMER_DATES)}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      <p className="note">
        Au Québec, les{" "}
        <a href={TIRE_LAW} target="_blank" rel="noreferrer">
          pneus d'hiver sont obligatoires
        </a>{" "}
        du 1er décembre au 15 mars.{" "}
        <a href="#automatisations">
          {rule.enabled ? "Changer les alertes" : "Les alertes sont désactivées"}
        </a>
      </p>
    </div>
  );
}

// --- Carnet -------------------------------------------------------------
function Log({ vehicleId, data, opened, open, show }: Shared) {
  const { busy, error, run } = useAction();
  const [all, setAll] = useState(false);
  const total = data.log.reduce((sum, entry) => sum + (entry.cost ?? 0), 0);

  return (
    <section>
      <h2>Carnet</h2>
      {data.log.length === 0 ? (
        <p className="muted">Chaque travail noté apparaîtra ici.</p>
      ) : (
        <>
          {total > 0 && <p className="muted">Total noté : {money.format(total)}</p>}
          <ul className="trips log">
            {data.log.slice(0, all ? undefined : FIRST_LINES).map((entry) => (
              <li key={entry.id}>
                {opened === `log:${entry.id}` ? (
                  <div className="task">
                    <h3>{entry.title}</h3>
                    <EntryForm
                      vehicleId={vehicleId}
                      entry={entry}
                      odometer={data.odometer_km}
                      submit="Enregistrer"
                      onSaved={show}
                      onCancel={() => open(null)}
                    />
                  </div>
                ) : (
                  <LogLine entry={entry} onEdit={() => open(`log:${entry.id}`)} />
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      {data.log.length > FIRST_LINES && (
        <button type="button" onClick={() => setAll(!all)}>
          {all ? "Voir moins" : `Voir les ${data.log.length} lignes`}
        </button>
      )}
      {opened === "log" ? (
        <div className="task">
          <h3>Nouveau travail</h3>
          <EntryForm
            vehicleId={vehicleId}
            odometer={data.odometer_km}
            submit="Noter"
            onSaved={show}
            onCancel={() => open(null)}
          />
        </div>
      ) : (
        <div className="pair">
          <button type="button" aria-label="Ajouter un travail" onClick={() => open("log")}>
            <Plus />
            Ajouter
          </button>
          {data.log.length > 0 && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void run(() => api.exportLog(vehicleId))}
            >
              <Download />
              Exporter
            </button>
          )}
        </div>
      )}
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </section>
  );
}

function LogLine({ entry, onEdit }: { entry: MaintenanceEntry; onEdit: () => void }) {
  return (
    <>
      <span>
        {entry.title}
        <small>
          {longDate(entry.done_on)}, {whole.format(entry.odometer_km)} km
        </small>
        {entry.note && <small>{entry.note}</small>}
        {entry.receipt && (
          <small className="attached">
            <Paperclip />
            Document joint
          </small>
        )}
      </span>
      {entry.cost !== null && <span className="cost">{money.format(entry.cost)}</span>}
      <button
        type="button"
        className="icon-only"
        aria-label={`Corriger : ${entry.title}, ${longDate(entry.done_on)}`}
        onClick={onEdit}
      >
        <Pencil />
      </button>
    </>
  );
}
