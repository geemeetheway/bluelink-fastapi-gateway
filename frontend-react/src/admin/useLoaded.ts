import { useCallback, useEffect, useState } from "react";
import { errorMessage, httpStatus } from "../api/client";

export interface Loaded<T> {
  data: T | null;
  error: string | null;
  /** Vrai pendant un chargement; les données précédentes restent affichées */
  stale: boolean;
  reload: () => void;
}

/**
 * Charge des données, et recommence quand `load` change. `load` doit être stable :
 * useCallback, ou une fonction définie hors du composant.
 */
export function useLoaded<T>(load: () => Promise<T>, onRefused: () => void): Loaded<T> {
  const [state, setState] = useState<{ data: T; load: () => Promise<T> } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let cancelled = false;
    load()
      .then((data) => {
        if (cancelled) return;
        setState({ data, load });
        setError(null);
      })
      .catch((cause) => {
        if (cancelled) return;
        if (httpStatus(cause) === 401) onRefused();
        else setError(errorMessage(cause));
      });
    return () => {
      cancelled = true;
    };
  }, [load, onRefused, version]);

  const reload = useCallback(() => setVersion((current) => current + 1), []);
  return { data: state?.data ?? null, error, stale: state?.load !== load, reload };
}
