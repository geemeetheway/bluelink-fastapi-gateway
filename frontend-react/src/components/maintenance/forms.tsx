import { useState } from "react";
import {
  addEntry,
  changeEntry,
  deleteEntry,
  deleteEntryReceipt,
  getEntryReceipt,
  sendEntryReceipt,
} from "../../api/insights";
import { localToday } from "../../format";
import { prepareReceipt } from "../../receipt";
import type {
  MaintenanceEntry,
  MaintenanceItem,
  MaintenanceItemWrite,
  MaintenanceOverview,
  Season,
  TireSet,
  TireSetWrite,
} from "../../types";
import { Field, Form } from "../Form";
import { ReceiptField } from "../ReceiptField";
import { Switch } from "../Switch";
import { SEASONS } from "./seasons";

const numberOrNull = (text: string) => (text === "" ? null : Number(text));
const asText = (value: number | null | undefined) => value?.toString() ?? "";

interface EntryFormProps {
  vehicleId: number;
  /** Ligne à corriger; absente pour une nouvelle */
  entry?: MaintenanceEntry;
  link?: { item_id: number } | { tire_set_id: number };
  odometer: number | null;
  submit: string;
  onSaved: (overview: MaintenanceOverview) => void;
  onCancel: () => void;
}

export function EntryForm(props: EntryFormProps) {
  const { vehicleId, entry, link, odometer, submit, onSaved, onCancel } = props;
  const free = !link && !entry?.item_id && !entry?.tire_set_id;
  const [title, setTitle] = useState(entry?.title ?? "");
  const [day, setDay] = useState(entry?.done_on ?? localToday());
  const [km, setKm] = useState(asText(entry?.odometer_km ?? odometer));
  const [cost, setCost] = useState(asText(entry?.cost));
  const [note, setNote] = useState(entry?.note ?? "");

  const [file, setFile] = useState<File | null>(null);
  /** Gardé si le document échoue : un nouvel essai ne crée pas une deuxième ligne. */
  const [saved, setSaved] = useState<MaintenanceOverview | null>(null);

  async function save() {
    // D'abord le document : illisible, il n'empêche pas de corriger avant d'enregistrer.
    const receipt = file && (await prepareReceipt(file));
    const payload = {
      item_id: entry?.item_id ?? null,
      tire_set_id: entry?.tire_set_id ?? null,
      ...link,
      title: free || entry ? title : null,
      done_on: day,
      odometer_km: Number(km),
      cost: numberOrNull(cost),
      note: note.trim() || null,
    };
    const known = entry?.id ?? (saved && newest(saved));
    const overview = await (known === null
      ? addEntry(vehicleId, payload)
      : changeEntry(vehicleId, known, payload));
    setSaved(overview);
    onSaved(
      receipt
        ? await sendEntryReceipt(vehicleId, known ?? newest(overview), receipt)
        : overview,
    );
  }

  return (
    <Form
      submit={submit}
      onSubmit={save}
      onCancel={() => (saved ? onSaved(saved) : onCancel())}
      remove={
        entry && {
          label: "Effacer du carnet",
          question: "Effacer cette ligne ? Les échéances et les pneus seront recalculés.",
          action: async () => onSaved(await deleteEntry(vehicleId, entry.id)),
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
      <ReceiptField
        name="le document"
        current={entry?.receipt}
        file={file}
        onFile={setFile}
        load={() => getEntryReceipt(vehicleId, entry!.id)}
        onRemove={async () => onSaved(await deleteEntryReceipt(vehicleId, entry!.id))}
      />
      <p className="note">Facture ou rapport, en photo ou en PDF. Facultatif.</p>
    </Form>
  );
}

/** La ligne qui vient d'être ajoutée porte le plus grand numéro. */
const newest = ({ log }: MaintenanceOverview) => Math.max(...log.map(({ id }) => id));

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
