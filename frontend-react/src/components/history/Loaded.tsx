import { type ReactNode, useEffect, useState } from "react";
import { errorMessage } from "../../api/client";
import { ErrorMessage } from "../ErrorMessage";

interface Props<T> {
  /** Fonction stable, définie hors du composant */
  load: (vehicleId: number, days: number) => Promise<T>;
  vehicleId: number;
  days?: number;
  /** Changer cette valeur relance le chargement */
  version?: number;
  children: (data: T) => ReactNode;
}

/** Charge des données; pendant un nouveau chargement, garde les précédentes à l'écran. */
export function Loaded<T>({ load, vehicleId, days = 0, version = 0, children }: Props<T>) {
  const [data, setData] = useState<{ value: T; key: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const key = `${vehicleId}/${days}/${version}`;

  useEffect(() => {
    let cancelled = false;
    load(vehicleId, days)
      .then((value) => {
        if (cancelled) return;
        setData({ value, key });
        setError(null);
      })
      .catch((cause) => !cancelled && setError(errorMessage(cause)));
    return () => {
      cancelled = true;
    };
  }, [load, vehicleId, days, key]);

  if (error) return <ErrorMessage>{error}</ErrorMessage>;
  if (!data) return <p className="muted">Chargement</p>;
  return (
    <div className="history" data-stale={data.key !== key}>
      {children(data.value)}
    </div>
  );
}
