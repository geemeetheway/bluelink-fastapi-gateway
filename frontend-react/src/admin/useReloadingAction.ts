import { useState } from "react";
import { errorMessage } from "../api/client";

export type RunAction = (action: () => Promise<unknown>) => Promise<void>;

/** Lance une action, puis recharge la liste; l'échec s'affiche au même endroit. */
export function useReloadingAction(reload: () => void) {
  const [error, setError] = useState<string | null>(null);
  const run: RunAction = async (action) => {
    setError(null);
    try {
      await action();
    } catch (cause) {
      setError(errorMessage(cause));
    }
    reload();
  };
  return { error, run };
}
