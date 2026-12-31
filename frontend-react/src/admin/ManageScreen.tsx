import { Download, Eye, EyeOff, Pencil, Smartphone, Trash2 } from "lucide-react";
import { useState } from "react";
import { errorMessage } from "../api/client";
import { Confirm } from "../components/Confirm";
import { ErrorMessage } from "../components/ErrorMessage";
import { fullDate, whole } from "../format";
import {
  deleteDevice,
  deleteVehicle,
  exportAll,
  getDevices,
  getRetention,
  getVehicles,
  saveRetention,
  updateVehicle,
} from "./api";
import type { AdminVehicle, Device, Retention } from "./types";
import { useLoaded } from "./useLoaded";

interface Props {
  onRefused: () => void;
}

export function ManageScreen({ onRefused }: Props) {
  return (
    <>
      <Vehicles onRefused={onRefused} />
      <Devices onRefused={onRefused} />
      <Data onRefused={onRefused} />
      <p className="note">
        Le préchauffage, la recharge, les alertes et le prix du kWh se règlent dans{" "}
        <a href="#automatisations">Automatisations</a>.
      </p>
    </>
  );
}

/** Lance une action, puis recharge la liste; l'échec s'affiche au même endroit. */
function useAction(reload: () => void) {
  const [error, setError] = useState<string | null>(null);
  async function run(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
    } catch (cause) {
      setError(errorMessage(cause));
    }
    reload();
  }
  return { error, run };
}

function Vehicles({ onRefused }: Props) {
  const { data, error, reload } = useLoaded(getVehicles, onRefused);
  const action = useAction(reload);
  return (
    <section>
      <h2>Véhicules</h2>
      {(error ?? action.error) && <ErrorMessage>{error ?? action.error}</ErrorMessage>}
      {data?.length === 0 && <p className="muted">Aucun véhicule.</p>}
      <ul className="managed">
        {data?.map((vehicle) => (
          <VehicleRow key={vehicle.id} vehicle={vehicle} run={action.run} />
        ))}
      </ul>
    </section>
  );
}

interface VehicleRowProps {
  vehicle: AdminVehicle;
  run: (action: () => Promise<unknown>) => Promise<void>;
}

function VehicleRow({ vehicle, run }: VehicleRowProps) {
  const [mode, setMode] = useState<"view" | "rename" | "delete">("view");
  const [name, setName] = useState(vehicle.nickname ?? "");
  const label = vehicle.nickname || `Véhicule ${vehicle.id}`;

  if (mode === "delete") {
    return (
      <li>
        <Confirm
          question={`Supprimer « ${label} » et tout son historique, pour toujours ? Exporte tes données d'abord.`}
          action="Supprimer"
          onConfirm={() => void run(() => deleteVehicle(vehicle.id))}
          onCancel={() => setMode("view")}
        />
      </li>
    );
  }
  if (mode === "rename") {
    return (
      <li>
        <form
          className="rename"
          onSubmit={(event) => {
            event.preventDefault();
            setMode("view");
            void run(() => updateVehicle(vehicle.id, { nickname: name }));
          }}
        >
          <input
            type="text"
            aria-label="Nouveau nom"
            maxLength={60}
            value={name}
            autoFocus
            onChange={(event) => setName(event.target.value)}
          />
          <button type="submit" className="primary">
            Enregistrer
          </button>
          <button type="button" onClick={() => setMode("view")}>
            Annuler
          </button>
        </form>
      </li>
    );
  }
  return (
    <li>
      <div>
        <p className="name">
          {label}
          {!vehicle.is_active && <span className="muted"> (masqué)</span>}
        </p>
        <p className="muted">
          {vehicle.linked ? "Lié à Hyundai" : "Ajouté à la main"}
          {vehicle.vin_end && `, série …${vehicle.vin_end}`}, {whole.format(vehicle.readings)}{" "}
          relevés
        </p>
      </div>
      <div className="row-actions">
        <button type="button" onClick={() => setMode("rename")}>
          <Pencil />
          Renommer
        </button>
        <button
          type="button"
          onClick={() =>
            void run(() => updateVehicle(vehicle.id, { is_active: !vehicle.is_active }))
          }
        >
          {vehicle.is_active ? <EyeOff /> : <Eye />}
          {vehicle.is_active ? "Masquer" : "Réafficher"}
        </button>
        <button type="button" onClick={() => setMode("delete")}>
          <Trash2 />
          Supprimer
        </button>
      </div>
    </li>
  );
}

function Devices({ onRefused }: Props) {
  const { data, error, reload } = useLoaded(getDevices, onRefused);
  const action = useAction(reload);
  return (
    <section>
      <h2>Appareils qui reçoivent les alertes</h2>
      {(error ?? action.error) && <ErrorMessage>{error ?? action.error}</ErrorMessage>}
      {data?.length === 0 && (
        <p className="muted">
          Aucun. Active les alertes dans Automatisations, sur l'appareil.
        </p>
      )}
      <ul className="managed">
        {data?.map((device) => (
          <DeviceRow key={device.id} device={device} run={action.run} />
        ))}
      </ul>
    </section>
  );
}

function DeviceRow({ device, run }: { device: Device; run: VehicleRowProps["run"] }) {
  return (
    <li>
      <div>
        <p className="name">
          <Smartphone />
          {device.label}
        </p>
        <p className="muted">
          {device.last_sent_at
            ? `Dernière alerte le ${fullDate(device.last_sent_at)}`
            : "Aucune alerte envoyée"}
        </p>
      </div>
      <div className="row-actions">
        <button type="button" onClick={() => void run(() => deleteDevice(device.id))}>
          <Trash2 />
          Retirer
        </button>
      </div>
    </li>
  );
}

const DURATIONS: { field: keyof Retention; label: string; hint: string }[] = [
  {
    field: "readings_days",
    label: "Relevés, trajets et consommation",
    hint: "L'historique et les rapports viennent d'eux.",
  },
  { field: "operations_days", label: "Demandes à Hyundai", hint: "Lectures et commandes." },
  { field: "events_days", label: "Automatisations et alertes", hint: "Journal." },
];

const CHOICES = [30, 90, 180, 365, 730];

function Data({ onRefused }: Props) {
  const { data, error, reload } = useLoaded(getRetention, onRefused);
  const action = useAction(reload);
  const [exporting, setExporting] = useState(false);
  return (
    <section>
      <h2>Données</h2>
      {(error ?? action.error) && <ErrorMessage>{error ?? action.error}</ErrorMessage>}
      {data &&
        DURATIONS.map(({ field, label, hint }) => (
          <label key={field} className="field">
            <span>
              {label}
              <small>{hint}</small>
            </span>
            <select
              value={data[field] ?? ""}
              onChange={({ target }) =>
                void action.run(() =>
                  saveRetention({
                    ...data,
                    [field]: target.value ? Number(target.value) : null,
                  }),
                )
              }
            >
              <option value="">Garder toujours</option>
              {CHOICES.map((days) => (
                <option key={days} value={days}>
                  {days < 365 ? `${days} jours` : days === 365 ? "1 an" : "2 ans"}
                </option>
              ))}
            </select>
          </label>
        ))}
      <p className="note">
        Le ménage se fait une fois par jour. Ce qui est effacé ne revient pas.
      </p>
      <button
        type="button"
        disabled={exporting}
        onClick={() => {
          setExporting(true);
          void action.run(exportAll).then(() => setExporting(false));
        }}
      >
        <Download />
        {exporting ? "Préparation" : "Télécharger toutes les données"}
      </button>
      <p className="note">
        Le fichier contient les positions et le numéro de série de la voiture. Garde-le pour
        toi.
      </p>
    </section>
  );
}
