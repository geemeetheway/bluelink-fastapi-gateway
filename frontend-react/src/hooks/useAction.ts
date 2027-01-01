import { useState } from "react";
import { errorMessage } from "../api/client";

/** Une action à la fois, avec son erreur à côté du bouton. Retourne faux si elle échoue. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<void>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await action();
      return true;
    } catch (cause) {
      setError(errorMessage(cause));
      return false;
    } finally {
      setBusy(false);
    }
  }

  return { busy, error, run };
}
