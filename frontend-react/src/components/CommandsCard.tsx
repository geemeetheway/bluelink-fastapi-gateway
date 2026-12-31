import { useState } from "react";
import { errorMessage } from "../api/client";
import { sendCommand, waitForCommand } from "../api/gateway";
import type { CommandPath, VehicleStatus } from "../types";

interface Props {
  vehicleId: number;
  status: VehicleStatus | null;
  /** Appelé quand la voiture a confirmé la commande */
  onDone: () => void;
  onError: (error: unknown) => void;
}

type Notice = { kind: "info" | "ok" | "error"; text: string };

const LIMITS = [50, 60, 70, 80, 90, 100];

export function CommandsCard({ vehicleId, status, onDone, onError }: Props) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [confirmUnlock, setConfirmUnlock] = useState(false);
  const [temperature, setTemperature] = useState(21);
  const [minutes, setMinutes] = useState(10);
  const [defrost, setDefrost] = useState(false);
  const [heatedWheel, setHeatedWheel] = useState(false);
  // Tant qu'on n'y touche pas, les limites affichées sont celles de la voiture.
  const [ac, setAc] = useState<number | null>(null);
  const [dc, setDc] = useState<number | null>(null);
  const acLimit = ac ?? status?.charge_limit_ac ?? 80;
  const dcLimit = dc ?? status?.charge_limit_dc ?? 80;

  async function send(label: string, path: CommandPath, options?: object) {
    setBusy(true);
    setConfirmUnlock(false);
    setNotice({ kind: "info", text: `${label} : envoyé, en attente de la voiture…` });
    try {
      const { action_id } = await sendCommand(vehicleId, path, options);
      const state = await waitForCommand(vehicleId, action_id);
      if (state === "success") {
        setNotice({ kind: "ok", text: `${label} : confirmé par la voiture.` });
        setAc(null);
        setDc(null);
        onDone();
      } else if (state === "failed") {
        setNotice({ kind: "error", text: `${label} : refusé par la voiture.` });
      } else {
        setNotice({
          kind: "error",
          text: `${label} : pas de confirmation. Vérifie l'état avant de recommencer.`,
        });
      }
    } catch (error) {
      setNotice({ kind: "error", text: `${label} : ${errorMessage(error)}` });
      onError(error);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <h2>Commandes</h2>
      <p role="status" className={`notice ${notice?.kind ?? ""}`}>
        {notice?.text ?? "La voiture peut prendre une minute à répondre."}
      </p>

      <fieldset disabled={busy}>
        <legend>Portes</legend>
        {confirmUnlock ? (
          <div className="row">
            <span>Déverrouiller la voiture ?</span>
            <button
              type="button"
              className="danger"
              onClick={() => send("Déverrouillage", "unlock")}
            >
              Oui, déverrouiller
            </button>
            <button type="button" onClick={() => setConfirmUnlock(false)}>
              Annuler
            </button>
          </div>
        ) : (
          <div className="row">
            <button
              type="button"
              className="primary"
              onClick={() => send("Verrouillage", "lock")}
            >
              Verrouiller
            </button>
            <button type="button" onClick={() => setConfirmUnlock(true)}>
              Déverrouiller
            </button>
          </div>
        )}
      </fieldset>

      <fieldset disabled={busy}>
        <legend>Climatisation</legend>
        <div className="row">
          <label>
            Température (°C)
            <input
              type="number"
              min={17}
              max={27}
              step={0.5}
              value={temperature}
              onChange={(event) => setTemperature(Number(event.target.value))}
            />
          </label>
          <label>
            Durée (min)
            <input
              type="number"
              min={1}
              max={30}
              value={minutes}
              onChange={(event) => setMinutes(Number(event.target.value))}
            />
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={defrost}
              onChange={(event) => setDefrost(event.target.checked)}
            />
            Dégivrage
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={heatedWheel}
              onChange={(event) => setHeatedWheel(event.target.checked)}
            />
            Volant et rétroviseurs chauffants
          </label>
        </div>
        <div className="row">
          <button
            type="button"
            className="primary"
            onClick={() =>
              send("Climatisation", "climate/start", {
                temperature,
                duration_minutes: minutes,
                defrost,
                heated_wheel: heatedWheel,
              })
            }
          >
            Démarrer
          </button>
          <button type="button" onClick={() => send("Arrêt de la climatisation", "climate/stop")}>
            Arrêter
          </button>
        </div>
      </fieldset>

      <fieldset disabled={busy}>
        <legend>Recharge</legend>
        <div className="row">
          <button
            type="button"
            className="primary"
            onClick={() => send("Recharge", "charge/start")}
          >
            Démarrer
          </button>
          <button type="button" onClick={() => send("Arrêt de la recharge", "charge/stop")}>
            Arrêter
          </button>
        </div>
        <div className="row">
          <LimitSelect label="Limite, lente" value={acLimit} onChange={setAc} />
          <LimitSelect label="Limite, rapide" value={dcLimit} onChange={setDc} />
          <button
            type="button"
            onClick={() =>
              send("Limites de recharge", "charge/limits", { ac: acLimit, dc: dcLimit })
            }
          >
            Appliquer les limites
          </button>
        </div>
      </fieldset>
    </section>
  );
}

function LimitSelect(props: { label: string; value: number; onChange: (value: number) => void }) {
  return (
    <label>
      {props.label}
      <select
        value={props.value}
        onChange={(event) => props.onChange(Number(event.target.value))}
      >
        {LIMITS.map((limit) => (
          <option key={limit} value={limit}>
            {limit} %
          </option>
        ))}
      </select>
    </label>
  );
}
