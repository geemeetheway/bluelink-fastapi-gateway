import { Camera, FileText, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import {
  addPublicCharge,
  changePublicCharge,
  deletePublicCharge,
  deleteReceipt,
  getReceipt,
  sendReceipt,
} from "../../api/insights";
import { localToday } from "../../format";
import { useAction } from "../../hooks/useAction";
import { prepareReceipt } from "../../receipt";
import type { PublicCharge } from "../../types";
import { ErrorMessage } from "../ErrorMessage";
import { Field, Form } from "../Form";

const NETWORKS = [
  "Circuit électrique",
  "ChargePoint",
  "Electrify Canada",
  "EVduty",
  "FLO",
  "Petro-Canada",
  "Shell Recharge",
  "Tesla",
];

interface Props {
  vehicleId: number;
  /** Paiement à corriger */
  charge?: PublicCharge;
  /** Fin de la recharge détectée. Absente : la date et l'heure sont demandées. */
  at?: string;
  onSaved: () => void;
  onCancel: () => void;
}

export function ChargeForm({ vehicleId, charge, at, onSaved, onCancel }: Props) {
  const when = charge?.at ?? at;
  const [day, setDay] = useState(localToday);
  const [time, setTime] = useState("");
  const [cost, setCost] = useState(charge?.cost.toString() ?? "");
  const [energy, setEnergy] = useState(charge?.energy_kwh?.toString() ?? "");
  const [network, setNetwork] = useState(charge?.network ?? "");
  const [note, setNote] = useState(charge?.note ?? "");
  const [file, setFile] = useState<File | null>(null);
  /** Gardé si le reçu échoue : un nouvel essai ne crée pas un deuxième paiement. */
  const [savedId, setSavedId] = useState(charge?.id);

  async function save() {
    // D'abord le reçu : illisible, il n'empêche pas de corriger avant d'enregistrer.
    const receipt = file && (await prepareReceipt(file));
    const payload = {
      at: when ?? new Date(`${day}T${time}`).toISOString(),
      cost: Number(cost),
      energy_kwh: energy ? Number(energy) : null,
      network: network.trim() || null,
      note: note.trim() || null,
    };
    const { id } = await (savedId === undefined
      ? addPublicCharge(vehicleId, payload)
      : changePublicCharge(vehicleId, savedId, payload));
    setSavedId(id);
    if (receipt) await sendReceipt(vehicleId, id, receipt);
    onSaved();
  }

  return (
    <Form
      submit="Enregistrer"
      onSubmit={save}
      onCancel={onCancel}
      remove={
        charge && {
          label: "Effacer ce coût",
          question: "Effacer ce coût et son reçu ?",
          action: async () => {
            await deletePublicCharge(vehicleId, charge.id);
            onSaved();
          },
        }
      }
    >
      {!when && (
        <>
          <Field label="Date" type="date" required value={day} onChange={setDay} />
          <Field label="Heure" type="time" required value={time} onChange={setTime} />
        </>
      )}
      <Field
        label="Montant payé, en dollars"
        hint="Taxes comprises. 0 si c'était gratuit."
        type="number"
        required
        min={0}
        max={1000}
        step={0.01}
        value={cost}
        onChange={setCost}
      />
      <Field
        label="Énergie, en kWh"
        hint="Facultatif. Celle du reçu est plus juste que l'estimation."
        type="number"
        min={0.01}
        max={500}
        step={0.01}
        value={energy}
        onChange={setEnergy}
      />
      <Field
        label="Réseau"
        hint="Facultatif"
        maxLength={40}
        list="networks"
        value={network}
        onChange={setNetwork}
      />
      <datalist id="networks">
        {NETWORKS.map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
      <Field label="Note" hint="Facultative" maxLength={200} value={note} onChange={setNote} />
      {charge?.receipt && !file && (
        <Receipt vehicleId={vehicleId} charge={charge} onRemoved={onSaved} />
      )}
      <label className="button file">
        <Camera />
        {file ? file.name : charge?.receipt ? "Remplacer le reçu" : "Joindre le reçu"}
        <input
          type="file"
          accept="image/*,application/pdf"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
      </label>
    </Form>
  );
}

interface ReceiptProps {
  vehicleId: number;
  charge: PublicCharge;
  onRemoved: () => void;
}

/** Chargé seulement à la demande. La clé d'accès empêche un simple lien. */
function Receipt({ vehicleId, charge, onRemoved }: ReceiptProps) {
  const [url, setUrl] = useState<string | null>(null);
  const { busy, error, run } = useAction();

  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );

  const show = () =>
    run(async () => setUrl(URL.createObjectURL(await getReceipt(vehicleId, charge.id))));

  return (
    <div className="receipt">
      {!url && (
        <button type="button" disabled={busy} onClick={() => void show()}>
          <FileText />
          Voir le reçu
        </button>
      )}
      {url && charge.receipt === "application/pdf" && (
        <a className="button" href={url} target="_blank" rel="noreferrer">
          <FileText />
          Ouvrir le PDF
        </a>
      )}
      {url && charge.receipt !== "application/pdf" && <img src={url} alt="Reçu" />}
      <button
        type="button"
        className="quiet"
        disabled={busy}
        onClick={() =>
          void run(async () => {
            await deleteReceipt(vehicleId, charge.id);
            onRemoved();
          })
        }
      >
        <Trash2 />
        Retirer le reçu
      </button>
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </div>
  );
}
