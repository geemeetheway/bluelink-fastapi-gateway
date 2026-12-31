import { useState } from "react";
import { errorMessage } from "../api/client";
import { sendCommand, waitForCommand } from "../api/gateway";
import type { CommandPath } from "../types";

export interface Notice {
  kind: "pending" | "ok" | "error";
  text: string;
}

export interface CommandRunner {
  busy: boolean;
  notice: Notice | null;
  dismiss: () => void;
  /** Retourne vrai si la voiture a confirmé. */
  send: (label: string, path: CommandPath, options?: object) => Promise<boolean>;
}

/** Une seule commande à la fois : la voiture n'en traite pas deux ensemble. */
export function useCommand(
  vehicleId: number,
  onDone: () => void,
  onError: (error: unknown) => void,
): CommandRunner {
  const [notice, setNotice] = useState<Notice | null>(null);

  async function send(label: string, path: CommandPath, options?: object) {
    setNotice({ kind: "pending", text: `${label} : en attente de la voiture` });
    try {
      const { action_id } = await sendCommand(vehicleId, path, options);
      const state = await waitForCommand(vehicleId, action_id);
      if (state === "success") {
        setNotice({ kind: "ok", text: `${label} : confirmé par la voiture` });
        onDone();
        return true;
      }
      setNotice({
        kind: "error",
        text:
          state === "failed"
            ? `${label} : refusé par la voiture.`
            : `${label} : pas de confirmation. Vérifie l'état avant de recommencer.`,
      });
    } catch (error) {
      setNotice({ kind: "error", text: `${label} : ${errorMessage(error)}` });
      onError(error);
    }
    return false;
  }

  return {
    busy: notice?.kind === "pending",
    notice,
    dismiss: () => setNotice(null),
    send,
  };
}
