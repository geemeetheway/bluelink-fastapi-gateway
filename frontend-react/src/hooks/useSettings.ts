import { useEffect, useRef, useState } from "react";
import { errorMessage } from "../api/client";
import { getSettings, saveSettings } from "../api/insights";
import type { VehicleConfig } from "../types";

const SAVE_DELAY_MS = 600;

export interface Settings {
  config: VehicleConfig | null;
  status: "idle" | "saving" | "saved";
  error: string | null;
  /** Applique tout de suite à l'écran, puis enregistre après une courte pause. */
  update: (changes: Partial<VehicleConfig>) => void;
  /**
   * Modification faite par le serveur. Ce qui attendait est enregistré d'abord :
   * sinon, l'enregistrement différé effacerait le résultat.
   */
  apply: (action: () => Promise<VehicleConfig>) => Promise<void>;
}

export function useSettings(vehicleId: number): Settings {
  const [config, setConfig] = useState<VehicleConfig | null>(null);
  const [status, setStatus] = useState<Settings["status"]>("idle");
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const pending = useRef<VehicleConfig | null>(null);

  useEffect(() => {
    let cancelled = false;
    getSettings(vehicleId)
      .then((loaded) => !cancelled && setConfig(loaded))
      .catch((cause) => !cancelled && setError(errorMessage(cause)));
    return () => {
      cancelled = true;
    };
  }, [vehicleId]);

  async function save() {
    window.clearTimeout(timer.current);
    const next = pending.current;
    if (!next) return;
    pending.current = null;
    try {
      await saveSettings(vehicleId, next);
      setStatus("saved");
    } catch (cause) {
      setStatus("idle");
      setError(`Réglages non enregistrés. ${errorMessage(cause)}`);
      // Revenir à ce que le serveur applique vraiment.
      getSettings(vehicleId).then(setConfig, () => undefined);
    }
  }

  function update(changes: Partial<VehicleConfig>) {
    if (!config) return;
    const next = { ...config, ...changes };
    pending.current = next;
    setConfig(next);
    setStatus("saving");
    setError(null);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void save(), SAVE_DELAY_MS);
  }

  async function apply(action: () => Promise<VehicleConfig>) {
    await save();
    setConfig(await action());
    setStatus("saved");
  }

  return { config, status, error, update, apply };
}
