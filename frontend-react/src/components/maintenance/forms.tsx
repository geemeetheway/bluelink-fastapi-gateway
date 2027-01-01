import { Check } from "lucide-react";
import { type FormEvent, type ReactNode, useState } from "react";
import { localToday } from "../../format";
import { useAction } from "../../hooks/useAction";
import type {
  EntryWrite,
  MaintenanceEntry,
  MaintenanceItem,
  MaintenanceItemWrite,
  Season,
  TireSet,
  TireSetWrite,
} from "../../types";
import { Confirm } from "../Confirm";
import { ErrorMessage } from "../ErrorMessage";
import { Switch } from "../Switch";
import { SEASONS } from "./seasons";

interface FieldProps {
  label: string;
  hint?: string;
  unit?: string;
  value: string;
  onChange: (value: string) => void;
  type?: "text" | "number" | "date";
  required?: boolean;
  min?: number;
  max?: number;
  step?: number;
  maxLength?: number;
}

function Field({ label, hint, value, onChange, type = "text", ...rest }: FieldProps) {
  return (
    <label className={type === "text" ? "field wide" : "field"}>
      <span>
        {label}
        {hint && <small>{hint}</small>}
      </span>
      <input
        {...rest}
        type={type}
        inputMode={type === "number" ? (rest.step ? "decimal" : "numeric") : undefined}
        max={type === "date" ? localToday() : rest.max}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

const numberOrNull = (text: string) => (text === "" ? null : Number(text));
const asText = (value: number | null | undefined) => value?.toString() ?? "";

interface FormProps {
  submit: string;
  onSubmit: () => Promise<void>;
  onCancel: () => void;
  remove?: { label: string; question: string; action: () => Promise<void> };
  children: ReactNode;
}

function Form({ submit, onSubmit, onCancel, remove, children }: FormProps) {
  const { busy, error, run } = useAction();
  const [confirming, setConfirming] = useState(false);

  function send(event: FormEvent) {
    event.preventDefault();
    void run(onSubmit);
  }

  if (confirming && remove) {
    return (
      <>
        <Confirm
          question={remove.question}
          action={remove.label}
          onConfirm={() => void run(remove.action).then(() => setConfirming(false))}
          onCancel={() => setConfirming(false)}
        />
        {error && <ErrorMessage>{error}</ErrorMessage>}
      </>
    );
  }
  return (
    <form className="task-form" onSubmit={send}>
      {children}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      <div className="pair">
        <button type="submit" className="primary" disabled={busy}>
          <Check />
          {submit}
        </button>
        <button type="button" onClick={onCancel}>
          Annuler
        </button>
      </div>
      {remove && (
        <button type="button" className="quiet" onClick={() => setConfirming(true)}>
          {remove.label}
        </button>
      )}
    </form>
  );
}

interface EntryFormProps {
  /** Ligne à corriger; absente pour une nouvelle */
  entry?: MaintenanceEntry;
  link?: { item_id: number } | { tire_set_id: number };
  odometer: number | null;
  submit: string;
  onSave: (entry: EntryWrite) => Promise<void>;
  onDelete?: () => Promise<void>;
  onCancel: () => void;
}

export function EntryForm(props: EntryFormProps) {
  const { entry, link, odometer, submit, onSave, onDelete, onCancel } = props;
  const free = !link && !entry?.item_id && !entry?.tire_set_id;
  const [title, setTitle] = useState(entry?.title ?? "");
  const [day, setDay] = useState(entry?.done_on ?? localToday());
  const [km, setKm] = useState(asText(entry?.odometer_km ?? odometer));
  const [cost, setCost] = useState(asText(entry?.cost));
  const [note, setNote] = useState(entry?.note ?? "");

  const save = () =>
    onSave({
      item_id: entry?.item_id ?? null,
      tire_set_id: entry?.tire_set_id ?? null,
      ...link,
      title: free || entry ? title : null,
      done_on: day,
      odometer_km: Number(km),
      cost: numberOrNull(cost),
      note: note.trim() || null,
    });

  return (
    <Form
      submit={submit}
      onSubmit={save}
      onCancel={onCancel}
      remove={
        onDelete && {
          label: "Effacer du carnet",
          question: "Effacer cette ligne ? Les échéances et les pneus seront recalculés.",
          action: onDelete,
        }
      }
    >
      {free && (
        <Field
          label="Travail fait"
          required
          maxLength={120}
          value={title}
          onChange={setTitle}
        />
      )}
      <Field label="Date" type="date" required value={day} onChange={setDay} />
      <Field
        label="Odomètre, en km"
        type="number"
        required
        min={0}
        value={km}
        onChange={setKm}
      />
      <Field
        label="Coût, en dollars"
        hint="Facultatif"
        type="number"
        min={0}
        step={0.01}
        value={cost}
        onChange={setCost}
      />
      <Field label="Note" hint="Facultative" maxLength={500} value={note} onChange={setNote} />
    </Form>
  );
}

interface ItemFormProps {
  item?: MaintenanceItem | (Partial<MaintenanceItemWrite> & { id?: undefined });
  /** Le carnet a déjà une date : le point de départ ne sert plus. */
  logged?: boolean;
  onSave: (item: MaintenanceItemWrite) => Promise<void>;
  onDelete?: () => Promise<void>;
  onCancel: () => void;
}

export function ItemForm({ item, logged, onSave, onDelete, onCancel }: ItemFormProps) {
  const [name, setName] = useState(item?.name ?? "");
  const [km, setKm] = useState(asText(item?.every_km));
  const [months, setMonths] = useState(asText(item?.every_months));
  const [since, setSince] = useState(item?.since_on ?? "");
  const [sinceKm, setSinceKm] = useState(asText(item?.since_km));

  const save = () =>
    onSave({
      name,
      every_km: numberOrNull(km),
      every_months: numberOrNull(months),
      since_on: since,
      since_km: Number(sinceKm),
      note: item?.note ?? null,
    });

  return (
    <Form
      submit={item?.id ? "Enregistrer" : "Suivre"}
      onSubmit={save}
      onCancel={onCancel}
      remove={
        onDelete && {
          label: "Ne plus suivre",
          question: "Ne plus suivre cet entretien ? Le carnet reste intact.",
          action: onDelete,
        }
      }
    >
      <Field label="Entretien" required maxLength={80} value={name} onChange={setName} />
      <Field
        label="Tous les, en km"
        type="number"
        required={!months}
        min={100}
        max={500000}
        value={km}
        onChange={setKm}
      />
      <Field
        label="Ou tous les, en mois"
        hint="Au premier des deux atteint"
        type="number"
        required={!km}
        min={1}
        max={240}
        value={months}
        onChange={setMonths}
      />
      {!logged && (
        <fieldset>
          <legend>La dernière fois</legend>
          <p className="note">Jamais fait ? Mets la date de livraison de l'auto et 0 km.</p>
          <Field label="Date" type="date" required value={since} onChange={setSince} />
          <Field
            label="Odomètre, en km"
            type="number"
            required
            min={0}
            value={sinceKm}
            onChange={setSinceKm}
          />
        </fieldset>
      )}
    </Form>
  );
}

interface TireFormProps {
  tires?: TireSet;
  onSave: (tires: TireSetWrite) => Promise<void>;
  onDelete?: () => Promise<void>;
  onCancel: () => void;
}

export function TireForm({ tires, onSave, onDelete, onCancel }: TireFormProps) {
  const [name, setName] = useState(tires?.name ?? "");
  const [season, setSeason] = useState<Season>(tires?.season ?? "winter");
  const [km, setKm] = useState(asText(tires?.start_km ?? 0));
  const [retired, setRetired] = useState(tires?.retired ?? false);

  return (
    <Form
      submit={tires ? "Enregistrer" : "Ajouter"}
      onSubmit={() => onSave({ name, season, start_km: Number(km), retired })}
      onCancel={onCancel}
      remove={
        onDelete && {
          label: "Effacer ce jeu",
          question: "Effacer ce jeu de pneus ?",
          action: onDelete,
        }
      }
    >
      <div className="choices three" role="radiogroup" aria-label="Saison">
        {(Object.keys(SEASONS) as Season[]).map((value) => (
          <label key={value}>
            <input
              type="radio"
              name="season"
              checked={season === value}
              onChange={() => setSeason(value)}
            />
            <span>{SEASONS[value].label}</span>
          </label>
        ))}
      </div>
      {season === "all_year" && (
        <p className="note">
          Aucun rappel de changement. Au Québec, ces pneus doivent être homologués pour
          l'hiver.
        </p>
      )}
      <Field
        label="Nom"
        hint="Marque ou modèle, par exemple"
        required
        maxLength={40}
        value={name}
        onChange={setName}
      />
      <Field
        label="Kilomètres déjà faits"
        hint="Avant d'être suivis ici"
        type="number"
        required
        min={0}
        value={km}
        onChange={setKm}
      />
      {tires && !tires.mounted && (
        <Switch label="Ce jeu ne sert plus" checked={retired} onChange={setRetired} />
      )}
    </Form>
  );
}
